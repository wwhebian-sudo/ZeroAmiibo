/*
 * st25r3916_emu.c - Lightweight ST25R3916 NTAG215 Amiibo Emulator for CardputerZero
 *
 * Designed specifically for M5Stack CardputerZero + Cap CC1101 (ST25R3916):
 *   - Power: /sys/class/leds/ext_5v_out/brightness=1, gpiochip0 line 26 = 1
 *   - SPI:   /dev/spidev0.2 (kernel CS2 on GPIO22 via spi0-spidev2-gpio22-overlay)
 *   - Mode:  SPI Mode 1, 4 MHz
 *   - Chip:  ST25R3916 / ST25R3916B (IC_IDENTITY & 0xF8 == 0x28)
 *
 * Implements hardware-accelerated ISO 14443-3A passive target anticollision
 * plus NTAG215 READ / FAST_READ / GET_VERSION / PWD_AUTH / WRITE / READ_SIG / HLTA.
 *
 * Usage:
 *   sudo st25r3916-emulate --file /path/to/tag.bin [--spi /dev/spidev0.2]
 *   sudo st25r3916-emulate --probe
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/spi/spidev.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

/* ST25R3916 Register Map (Space A) */
#define REG_IO_CONF1            0x00U
#define REG_IO_CONF2            0x01U
#define REG_OP_CTRL             0x02U
#define REG_MODE                0x03U
#define REG_BIT_RATE            0x04U
#define REG_ISO14443A_NFC       0x05U
#define REG_PASSIVE_TARGET      0x08U
#define REG_AUX                 0x0AU
#define REG_IRQ_MASK_MAIN       0x16U
#define REG_IRQ_MASK_TIMER_NFC  0x17U
#define REG_IRQ_MASK_ERROR_WUP  0x18U
#define REG_IRQ_MASK_TARGET     0x19U
#define REG_IRQ_MAIN            0x1AU
#define REG_IRQ_TIMER_NFC       0x1BU
#define REG_IRQ_ERROR_WUP       0x1CU
#define REG_IRQ_TARGET          0x1DU
#define REG_FIFO_STATUS1        0x1EU
#define REG_FIFO_STATUS2        0x1FU
#define REG_PASSIVE_TGT_STATUS  0x21U
#define REG_NUM_TX_BYTES1       0x22U
#define REG_NUM_TX_BYTES2       0x23U
#define REG_PT_MOD              0x29U
#define REG_FIELD_THRESH_ACTV   0x2AU
#define REG_FIELD_THRESH_DEACTV 0x2BU
#define REG_AUX_DISPLAY         0x31U
#define REG_IC_IDENTITY         0x3FU

/* ST25R3916 Direct Commands */
#define CMD_SET_DEFAULT         0xC1U
#define CMD_STOP                0xC2U
#define CMD_TRANSMIT_WITH_CRC   0xC4U
#define CMD_TRANSMIT_NO_CRC     0xC5U
#define CMD_GOTO_SENSE          0xCDU
#define CMD_GOTO_SLEEP          0xCEU
#define CMD_CLEAR_FIFO          0xDBU
#define CMD_SPACE_B_ACCESS      0xFBU

/* SPI prefix bits */
#define SPI_READ_REG            0x40U
#define SPI_WRITE_REG           0x00U
#define SPI_FIFO_LOAD           0x80U
#define SPI_FIFO_READ           0x9FU
#define SPI_PT_MEM_WRITE_A      0xA0U

/* IRQ flags */
#define IRQ_MAIN_RXS            (1U << 5)
#define IRQ_MAIN_RXE            (1U << 4)
#define IRQ_MAIN_TXE            (1U << 3)
#define IRQ_MAIN_OSC            (1U << 7)

#define IRQ_TGT_WU_A            (1U << 0)
#define IRQ_TGT_WU_A_X          (1U << 1)
#define IRQ_TGT_SDD_C           (1U << 4)

#define NTAG215_PAGES           135U
#define NTAG215_BYTES           (NTAG215_PAGES * 4U) /* 540 */

static volatile sig_atomic_t g_running = 1;
static int g_spi_fd = -1;
static pid_t g_gpioset_pid = -1;
static uint8_t g_tag[NTAG215_BYTES];
static uint8_t g_uid7[7];
static uint8_t g_sig32[32];
static uint32_t g_read_count = 0;

static void on_sig(int sig) {
    (void)sig;
    g_running = 0;
}

static void msleep(int ms) {
    struct timespec ts = { .tv_sec = ms / 1000, .tv_nsec = (ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static int spi_xfer(const uint8_t *tx, uint8_t *rx, size_t len) {
    struct spi_ioc_transfer tr;
    memset(&tr, 0, sizeof(tr));
    tr.tx_buf = (unsigned long)tx;
    tr.rx_buf = (unsigned long)rx;
    tr.len = (uint32_t)len;
    tr.speed_hz = 4000000;
    tr.bits_per_word = 8;
    return ioctl(g_spi_fd, SPI_IOC_MESSAGE(1), &tr);
}

static uint8_t st_read_reg(uint8_t reg) {
    uint8_t tx[2] = { (uint8_t)(SPI_READ_REG | (reg & 0x3FU)), 0x00 };
    uint8_t rx[2] = { 0, 0 };
    if (spi_xfer(tx, rx, 2) < 0) return 0;
    return rx[1];
}

static void st_write_reg(uint8_t reg, uint8_t val) {
    uint8_t tx[2] = { (uint8_t)(SPI_WRITE_REG | (reg & 0x3FU)), val };
    uint8_t rx[2] = { 0, 0 };
    spi_xfer(tx, rx, 2);
}

static void st_write_reg_b(uint8_t reg_b, uint8_t val) {
    uint8_t tx[3] = { CMD_SPACE_B_ACCESS, (uint8_t)(SPI_WRITE_REG | (reg_b & 0x3FU)), val };
    uint8_t rx[3] = { 0, 0, 0 };
    spi_xfer(tx, rx, 3);
}

static void st_cmd(uint8_t cmd) {
    uint8_t tx[1] = { cmd };
    uint8_t rx[1] = { 0 };
    spi_xfer(tx, rx, 1);
}

static void st_write_ptmem_a(const uint8_t *buf15) {
    uint8_t tx[16];
    uint8_t rx[16];
    tx[0] = SPI_PT_MEM_WRITE_A;
    memcpy(&tx[1], buf15, 15);
    spi_xfer(tx, rx, 16);
}

static void st_fifo_load(const uint8_t *data, size_t len) {
    uint8_t tx[260];
    uint8_t rx[260];
    if (len > 256) len = 256;
    tx[0] = SPI_FIFO_LOAD;
    memcpy(&tx[1], data, len);
    spi_xfer(tx, rx, len + 1);
}

static size_t st_fifo_read(uint8_t *out, size_t len) {
    uint8_t tx[260];
    uint8_t rx[260];
    if (len > 256) len = 256;
    memset(tx, 0, len + 1);
    tx[0] = SPI_FIFO_READ;
    if (spi_xfer(tx, rx, len + 1) < 0) return 0;
    memcpy(out, &rx[1], len);
    return len;
}

static void st_transmit_bytes(const uint8_t *data, size_t len, bool with_crc) {
    st_cmd(CMD_STOP);
    st_cmd(CMD_CLEAR_FIFO);
    st_write_reg(REG_NUM_TX_BYTES1, (uint8_t)((len >> 5) & 0xFFU));
    st_write_reg(REG_NUM_TX_BYTES2, (uint8_t)((len & 0x1FU) << 3));
    st_fifo_load(data, len);
    st_cmd(with_crc ? CMD_TRANSMIT_WITH_CRC : CMD_TRANSMIT_NO_CRC);
}

static void st_transmit_4bits(uint8_t nibble) {
    uint8_t b = nibble & 0x0FU;
    st_cmd(CMD_STOP);
    st_cmd(CMD_CLEAR_FIFO);
    st_write_reg(REG_NUM_TX_BYTES1, 0x00);
    st_write_reg(REG_NUM_TX_BYTES2, 0x04); /* 0 full bytes, 4 bits */
    st_fifo_load(&b, 1);
    st_cmd(CMD_TRANSMIT_NO_CRC);
}

static void enable_cap_power(void) {
    FILE *f = fopen("/sys/class/leds/ext_5v_out/brightness", "w");
    if (f) {
        fputs("1", f);
        fclose(f);
    }
    /* Hold gpiochip0 line 26 high; track PID so we terminate it cleanly on exit */
    if (access("/usr/bin/gpioset", X_OK) == 0) {
        pid_t pid = fork();
        if (pid == 0) {
            int devnull = open("/dev/null", O_RDWR);
            if (devnull >= 0) {
                dup2(devnull, 0);
                dup2(devnull, 1);
                dup2(devnull, 2);
                close(devnull);
            }
            execl("/usr/bin/gpioset", "gpioset", "-c", "gpiochip0", "26=1", NULL);
            _exit(127);
        } else if (pid > 0) {
            g_gpioset_pid = pid;
        }
        msleep(60);
    }
}

static void release_cap_power(void) {
    if (g_gpioset_pid > 0) {
        kill(g_gpioset_pid, SIGTERM);
        int status = 0;
        for (int i = 0; i < 10; i++) {
            if (waitpid(g_gpioset_pid, &status, WNOHANG) != 0) break;
            msleep(20);
        }
        kill(g_gpioset_pid, SIGKILL);
        waitpid(g_gpioset_pid, &status, WNOHANG);
        g_gpioset_pid = -1;
    }
}

static int ensure_spidev(const char *spi_path) {
    if (access(spi_path, F_OK) == 0) return 0;
    if (strcmp(spi_path, "/dev/spidev0.2") == 0) {
        int rc = system("dtoverlay spi0-spidev2-gpio22-overlay >/dev/null 2>&1");
        (void)rc;
        msleep(120);
    }
    return access(spi_path, F_OK);
}

static int init_st25r3916_target(void) {
    st_cmd(CMD_SET_DEFAULT);
    msleep(15);

    uint8_t id = st_read_reg(REG_IC_IDENTITY);
    if ((id & 0xF8U) != 0x28U) {
        fprintf(stderr, "ERROR: Unexpected IC_IDENTITY=0x%02X (expected 0x28..0x2F)\n", id);
        return -1;
    }
    printf("CHIP_OK: ST25R3916 (IC_IDENTITY=0x%02X)\n", id);
    fflush(stdout);

    /* Configure 3.3V operation & MISO pull-down */
    st_write_reg(REG_IO_CONF1, 0x07);
    st_write_reg(REG_IO_CONF2, 0x80 | 0x08);

    /* Enable oscillator and wait for osc_ok */
    st_write_reg(REG_OP_CTRL, 0x80);
    for (int i = 0; i < 50; i++) {
        if (st_read_reg(REG_AUX_DISPLAY) & (1U << 4)) break;
        msleep(2);
    }

    /* Passive Target NFC-A 106 kbps (ST RFAL Listen Mode sequence) */
    st_write_reg(REG_BIT_RATE, 0x00);
    st_write_reg(REG_ISO14443A_NFC, 0x00);
    /* Disable 212/424 & AP2P auto responses, keep 106k ISO14443-A HW anticollision ON */
    st_write_reg(REG_PASSIVE_TARGET, (1U << 3) | (1U << 2));
    /* Set NFCID1 length = 7 bytes (ST25R3916_REG_AUX_nfc_id_7bytes = 1U << 4 = 0x10) */
    st_write_reg(REG_AUX, 0x10);

    /* Enable internal driver load modulation (lm_dri=1 << 4 = 0x10) and MAX modulation depth (0xF0) */
    st_write_reg_b(0x28, 0x10);
    st_write_reg(REG_PT_MOD, 0xF0);

    /* Build 15-byte PTMem-A config (per ST RFAL rfal_rfst25r3916.cpp) */
    uint8_t ptm_a[15];
    memset(ptm_a, 0, sizeof(ptm_a));
    memcpy(&ptm_a[0], g_uid7, 7);
    ptm_a[10] = 0x44; /* SENS_RES (ATQA) byte 0 - NTAG215 */
    ptm_a[11] = 0x00; /* SENS_RES (ATQA) byte 1 */
    ptm_a[12] = 0x04; /* SEL_RES1: incomplete UID (7-byte cascade) */
    ptm_a[13] = 0x00; /* SEL_RES2: NTAG215 / Type 2 Tag */
    ptm_a[14] = 0x00; /* SEL_RES3 */
    st_write_ptmem_a(ptm_a);

    /* Mode: Target + om3 + om0 (0x80|0x40|0x08 = 0xC8) per ST RFAL L2759 */
    st_write_reg(REG_MODE, 0xC8);
    /* Enable RX/TX/Target IRQs (mask=0 enables interrupt bit) */
    st_write_reg(REG_IRQ_MASK_MAIN, 0x00);
    st_write_reg(REG_IRQ_MASK_TIMER_NFC, 0x00);
    st_write_reg(REG_IRQ_MASK_ERROR_WUP, 0x00);
    st_write_reg(REG_IRQ_MASK_TARGET, 0x00);

    /* Clear pending IRQs */
    (void)st_read_reg(REG_IRQ_MAIN);
    (void)st_read_reg(REG_IRQ_TIMER_NFC);
    (void)st_read_reg(REG_IRQ_ERROR_WUP);
    (void)st_read_reg(REG_IRQ_TARGET);

    /* Maximum external field sensitivity for Joy-Con right-stick NFC */
    st_write_reg(REG_FIELD_THRESH_ACTV, 0x08);   /* trg=75mV, rfe=25mV */
    st_write_reg(REG_FIELD_THRESH_DEACTV, 0x08);

    /* Enable oscillator (bit7) + RX (bit6) + Auto External Field Detector (bits 1:0 = 0b11) */
    st_write_reg(REG_OP_CTRL, 0x80 | 0x40 | 0x03);
    st_cmd(CMD_STOP);
    st_cmd(CMD_GOTO_SENSE);

    printf("REGS: OP=0x%02X MODE=0x%02X AUX=0x%02X PT=0x%02X DISP=0x%02X TH=0x%02X\n",
           st_read_reg(REG_OP_CTRL), st_read_reg(REG_MODE), st_read_reg(REG_AUX),
           st_read_reg(REG_PASSIVE_TARGET), st_read_reg(REG_AUX_DISPLAY),
           st_read_reg(REG_FIELD_THRESH_ACTV));
    fflush(stdout);

    printf("READY: UID=%02X:%02X:%02X:%02X:%02X:%02X:%02X\n",
           g_uid7[0], g_uid7[1], g_uid7[2], g_uid7[3], g_uid7[4], g_uid7[5], g_uid7[6]);
    fflush(stdout);
    return 0;
}

static void handle_ntag215_cmd(const uint8_t *cmd, size_t len) {
    if (len < 1) return;
    uint8_t op = cmd[0];

    /* READ (0x30 <page>) -> 16 bytes (4 pages, wraps around 135) */
    if (op == 0x30 && len >= 2) {
        uint8_t page = cmd[1];
        uint8_t resp[16];
        for (int i = 0; i < 4; i++) {
            uint8_t p = (uint8_t)((page + i) % NTAG215_PAGES);
            memcpy(&resp[i * 4], &g_tag[p * 4], 4);
        }
        st_transmit_bytes(resp, 16, true);
        g_read_count++;
        if (g_read_count == 1 || (g_read_count % 5) == 0) {
            printf("READ_COUNT=%u\n", g_read_count);
            fflush(stdout);
        }
        return;
    }

    /* FAST_READ (0x3A <start> <end>) */
    if (op == 0x3A && len >= 3) {
        uint8_t start = cmd[1];
        uint8_t end = cmd[2];
        if (end >= start && end < NTAG215_PAGES && (size_t)(end - start + 1) * 4 <= 240) {
            size_t nbytes = (size_t)(end - start + 1) * 4;
            st_transmit_bytes(&g_tag[start * 4], nbytes, true);
            g_read_count++;
            printf("READ_COUNT=%u\n", g_read_count);
            fflush(stdout);
        } else {
            st_transmit_4bits(0x00); /* NAK */
        }
        return;
    }

    /* GET_VERSION (0x60) -> NTAG215 version bytes */
    if (op == 0x60) {
        static const uint8_t ver[8] = { 0x00, 0x04, 0x04, 0x02, 0x01, 0x00, 0x11, 0x03 };
        st_transmit_bytes(ver, sizeof(ver), true);
        return;
    }

    /* PWD_AUTH (0x1B <pwd0..pwd3>) -> PACK (2 bytes) */
    if (op == 0x1B && len >= 5) {
        uint8_t pack[2] = { 0x80, 0x80 };
        if (g_tag[134 * 4] != 0 || g_tag[134 * 4 + 1] != 0) {
            pack[0] = g_tag[134 * 4];
            pack[1] = g_tag[134 * 4 + 1];
        }
        st_transmit_bytes(pack, 2, true);
        return;
    }

    /* READ_SIG (0x3C <addr>) -> 32 bytes */
    if (op == 0x3C) {
        st_transmit_bytes(g_sig32, 32, true);
        return;
    }

    /* WRITE (0xA2 <page> <d0..d3>) -> update RAM copy and ACK (0x0A) */
    if (op == 0xA2 && len >= 6) {
        uint8_t page = cmd[1];
        if (page >= 4 && page < NTAG215_PAGES) {
            memcpy(&g_tag[page * 4], &cmd[2], 4);
        }
        st_transmit_4bits(0x0A); /* ACK */
        return;
    }

    /* HLTA (0x50 0x00) */
    if (op == 0x50 && len >= 2 && cmd[1] == 0x00) {
        st_cmd(CMD_GOTO_SLEEP);
        return;
    }

    /* Unknown command -> NAK */
    st_transmit_4bits(0x00);
}

static int load_tag_file(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "ERROR: Cannot open %s: %s\n", path, strerror(errno));
        return -1;
    }
    memset(g_tag, 0, sizeof(g_tag));
    memset(g_sig32, 0, sizeof(g_sig32));
    size_t n = fread(g_tag, 1, sizeof(g_tag), f);
    if (n >= 532) {
        /* Read optional 32-byte signature from 572-byte dumps */
        size_t sn = fread(g_sig32, 1, 32, f);
        (void)sn;
    }
    fclose(f);
    if (n < 532) {
        fprintf(stderr, "ERROR: Tag file too small (%zu bytes, expected >=532)\n", n);
        return -1;
    }
    g_uid7[0] = g_tag[0];
    g_uid7[1] = g_tag[1];
    g_uid7[2] = g_tag[2];
    g_uid7[3] = g_tag[4];
    g_uid7[4] = g_tag[5];
    g_uid7[5] = g_tag[6];
    g_uid7[6] = g_tag[7];
    return 0;
}

int main(int argc, char **argv) {
    const char *spi_path = "/dev/spidev0.2";
    const char *file_path = NULL;
    bool probe_only = false;
    bool debug_log = false;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--spi") == 0 && i + 1 < argc) {
            spi_path = argv[++i];
        } else if (strcmp(argv[i], "--file") == 0 && i + 1 < argc) {
            file_path = argv[++i];
        } else if (strcmp(argv[i], "emulate") == 0) {
            continue;
        } else if (strcmp(argv[i], "--probe") == 0) {
            probe_only = true;
        } else if (strcmp(argv[i], "--debug") == 0) {
            debug_log = true;
        } else if (strcmp(argv[i], "--keys") == 0 && i + 1 < argc) {
            ++i; /* handled by caller re-signer when present */
        }
    }

    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);

    enable_cap_power();
    if (ensure_spidev(spi_path) != 0) {
        fprintf(stderr, "ERROR: SPI device %s not found\n", spi_path);
        return 1;
    }

    g_spi_fd = open(spi_path, O_RDWR);
    if (g_spi_fd < 0) {
        fprintf(stderr, "ERROR: Cannot open %s: %s\n", spi_path, strerror(errno));
        return 1;
    }
    uint8_t mode = SPI_MODE_1;
    uint32_t speed = 4000000;
    ioctl(g_spi_fd, SPI_IOC_WR_MODE, &mode);
    ioctl(g_spi_fd, SPI_IOC_WR_MAX_SPEED_HZ, &speed);

    if (probe_only) {
        st_cmd(CMD_SET_DEFAULT);
        msleep(15);
        uint8_t id = st_read_reg(REG_IC_IDENTITY);
        printf("IC_IDENTITY=0x%02X\n", id);
        close(g_spi_fd);
        release_cap_power();
        return ((id & 0xF8U) == 0x28U) ? 0 : 2;
    }

    if (!file_path) {
        fprintf(stderr, "Usage: %s emulate --file <tag.bin> [--spi /dev/spidev0.2]\n", argv[0]);
        close(g_spi_fd);
        release_cap_power();
        return 1;
    }
    if (load_tag_file(file_path) != 0) {
        close(g_spi_fd);
        release_cap_power();
        return 1;
    }
    if (init_st25r3916_target() != 0) {
        close(g_spi_fd);
        release_cap_power();
        return 1;
    }

    uint8_t rx_buf[256];
    uint8_t last_pta_state = 0xFF;
    uint8_t last_efd = 0xFF;
    uint32_t last_reported_rc = 0;
    while (g_running) {
        uint8_t disp = st_read_reg(REG_AUX_DISPLAY);
        uint8_t efd = (disp >> 6) & 1U;
        if (efd != last_efd) {
            printf("EFD=%u\n", efd);
            fflush(stdout);
            last_efd = efd;
        }

        if (efd == 0) {
            /* Adaptive idle sleep: slashes CPU from ~34% to <1% when no Switch RF field */
            struct timespec ts = { .tv_sec = 0, .tv_nsec = 5000000L }; /* 5 ms */
            nanosleep(&ts, NULL);
            continue;
        }

        uint8_t irq_main = st_read_reg(REG_IRQ_MAIN);
        uint8_t irq_tgt = st_read_reg(REG_IRQ_TARGET);
        uint8_t irq_tim = st_read_reg(REG_IRQ_TIMER_NFC);
        (void)st_read_reg(REG_IRQ_ERROR_WUP);

        if (debug_log) {
            uint8_t pta_state = st_read_reg(REG_PASSIVE_TGT_STATUS) & 0x0FU;
            if (pta_state != last_pta_state) {
                printf("PTA_STATE=0x%X (main=0x%02X tgt=0x%02X tim=0x%02X)\n",
                       pta_state, irq_main, irq_tgt, irq_tim);
                fflush(stdout);
                last_pta_state = pta_state;
            }
        }

        if (irq_tgt & IRQ_TGT_SDD_C) {
            printf("ACTIVATED\n");
            fflush(stdout);
        }
        if (debug_log && (irq_tgt & (IRQ_TGT_WU_A | IRQ_TGT_WU_A_X))) {
            printf("WU_A\n");
            fflush(stdout);
        }

        if (irq_main & IRQ_MAIN_RXE) {
            uint8_t fs1 = st_read_reg(REG_FIFO_STATUS1);
            uint8_t fs2 = st_read_reg(REG_FIFO_STATUS2);
            size_t n = (size_t)fs1 | (((size_t)(fs2 >> 6) & 0x03U) << 8);
            if (n > 0 && n <= sizeof(rx_buf)) {
                st_fifo_read(rx_buf, n);
                if (debug_log) {
                    printf("RX len=%zu op=0x%02X\n", n, rx_buf[0]);
                    fflush(stdout);
                }
                handle_ntag215_cmd(rx_buf, n);
                if (g_read_count != last_reported_rc) {
                    printf("READ_COUNT=%u\n", g_read_count);
                    fflush(stdout);
                    last_reported_rc = g_read_count;
                }
            } else {
                st_cmd(CMD_CLEAR_FIFO);
            }
        }
        /* Fast polling while external 13.56 MHz field is active */
        struct timespec ts = { .tv_sec = 0, .tv_nsec = 100000L }; /* 100 us */
        nanosleep(&ts, NULL);
    }

    /* Power down RF/target cleanly and release gpioset child */
    st_cmd(CMD_STOP);
    st_write_reg(REG_OP_CTRL, 0x00);
    close(g_spi_fd);
    release_cap_power();
    printf("STOPPED READ_COUNT=%u\n", g_read_count);
    return 0;
}
