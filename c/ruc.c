#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <arpa/inet.h>
#include <endian.h>
#include <time.h>

/*
 * Print information about how to use this program.
 */
void usage(void) {
    fprintf(stderr, "Usage: ruc PACKET-SIZE NUM-PACKETS [OPTIONS]...\n\n");
    fprintf(stderr, "ROACH2 Udp Client. Basic client for receiving UDP packets from ROACH2.\n\n");
    fprintf(stderr, "Options:\n\n");
    fprintf(stderr, "-v\t\tprint information about each packet recieved\n");
    fprintf(stderr, "--ip ip\t\tIP address to listen on\n");
    fprintf(stderr, "--port port\tport to listen on\n");
    fprintf(stderr, "--check\t\tverify that no packets were skipped\n");
    fprintf(stderr, "--stdout\twrite packets to stdout, can't be used with --file\n");
    fprintf(stderr, "--file file\twrite packets to a file using intermediate format\n");
    fprintf(stderr, "--raw\t\twrite raw packet data. Must be used with --file or --stdout\n");
    fprintf(stderr, "--help\t\tprint this message\n");
    exit(1);
}

/*
 * Simple wrapper around fwrite(3) that does (very) basic error
 * handling.
 */
void fwrite2(const void *ptr, size_t size, size_t nmemb, FILE *stream)
{
    size_t ret = fwrite(ptr, size, nmemb, stream);
    if (ret != nmemb) {
        perror("fwrite");
        exit(1);
    }
}

/*
 * Print summary of packet data to stdout.
 */

void print_packet(char *packet, ssize_t len, size_t packet_num)
{
    uint8_t type = packet[0];
    uint8_t version = packet[1];

    uint16_t nchan = ntohs(*(uint16_t *)(packet + 2));
    uint16_t nsamp = ntohs(*(uint16_t *)(packet + 4));
    uint16_t flags = ntohs(*(uint16_t *)(packet + 6));
    uint64_t samp_num = be64toh(*(uint64_t *)(packet + 8));

    unsigned int is_signed = (flags & 0x4) != 0;
    unsigned int is_complex = (flags & 0x10) != 0;
    int word_len = 1 << (flags & 0x3); // in bytes

    // Print summary of the header
    printf("Received %zd bytes: packet %zu ", len, packet_num);
    printf("[ %lu type/vers %u/%u ", samp_num, type, version);
    printf("nchan/nsamp %u/%u ", nchan, nsamp);
    printf("flags 0x%x ", flags);
    printf("(%u byte ", word_len);
    if (is_signed)
        printf("signed ");
    else
        printf("unsigned ");
    if (is_complex)
        printf("complex) ");
    else
        printf("real) ");
    printf("]:");

    // Now print first 32 bytes of the packet body, as hex, with spaces
    // between words.
    for (int i = 0; i < 32 && i < (len-16); i++) {
        if ((i % word_len) == 0) {
            printf(" ");
        }
        printf("%02x", (uint8_t)packet[16+i]);
    }
    printf(" ...\n");

    /*
    // This might come in handy if I decide to print interpreted packet data in the future 
    switch (pkt.g_word_len) {
    case 1:
        os << ((uint8_t *)pkt.g_data)[i] << " ";
        break;
    case 2:
        os << ((uint16_t *)pkt.g_data)[i] << " ";
        break;
    case 4:
        os << ((uint32_t *)pkt.g_data)[i] << " ";
        break;
    case 8:
        os << ((uint64_t *)pkt.g_data)[i] << " ";
        break;
    }
    */
}

/*
 * The program itself.
 */
int main(int argc, char **argv) {
    size_t packet_size;
    uint32_t num_packets;
    char *buf;
    char *filename = NULL;
    int check_mode = 0, verbose_mode = 0, raw_mode = 0, stdout_mode = 0;
    FILE *fp = NULL;
    struct sockaddr_in my_addr;
    int s;
    uint64_t prev = 0;
    int sockbufsize = 536870912;
    uint16_t port = 60000;
    const char *ip = "192.168.3.1";

    /*
     * Process command-line arguments
     */

    if (argc < 3) {
        usage();
    }

    packet_size = atoi(argv[1]);
    num_packets = atoi(argv[2]);

    argc -= 2;
    argv += 2;

    while (--argc > 0) {
        argv++;
        if (strcmp(argv[0], "--help") == 0) {
            usage();
        } else if (strcmp(argv[0], "-v") == 0) {
            verbose_mode = 1;
        } else if (strcmp(argv[0], "--raw") == 0) {
            raw_mode = 1;
        } else if (strcmp(argv[0], "--stdout") == 0) {
            stdout_mode = 1;
        } else if (strcmp(argv[0], "--check") == 0) {
            check_mode = 1;
        } else if (strcmp(argv[0], "--ip") == 0) {
            ip = argv[1];
            argv++;
            argc--;
        } else if (strcmp(argv[0], "--port") == 0) {
            port = atoi(argv[1]);
            argv++;
            argc--;
        } else if (strcmp(argv[0], "--file") == 0) {
            filename = argv[1];
            argv++;
            argc--;
        } else {
            usage();
        }
    }

    if (stdout_mode && filename) {
        usage();
    }

    /*
     * Setup required data structures
     */
    
    /* Buffer to hold packet data.*/
    buf = (char *)malloc(packet_size);
    if (buf == NULL) {
        perror("malloc");
        exit(1);
    }
    
    /* If writing to a file, determine filename and open file. The
       filename prefix is the unix time. Also write the ROACH2 status
       file. */
    if (filename != NULL) {
        char full_filename[strlen(filename) + 1 + 10 + 1];
        sprintf(full_filename, "%d_%s", (unsigned)time(NULL), filename);
        printf("%s\n", full_filename);
        fp = fopen(full_filename, "w");
        
        if (fp == NULL) {
            // xxx error handling
            printf("err: %d\n", errno);
            return 0;
        }

        //char command[strlen("r2_status > ") + strlen(full_filename) + 3 + 1];
        //sprintf(command, "%s%s.rd", "r2_status > ", full_filename);
        //system(command);
    }

    /* Set file pointer for stdout mode */
    if (stdout_mode) {
        fp = stdout;
    }

    /*
     * Setup network stuff for UDP
     */
    
    memset((char *)&my_addr, 0, sizeof(my_addr));
    my_addr.sin_family = AF_INET;
    my_addr.sin_port = htons(port);
    my_addr.sin_addr.s_addr = inet_addr(ip);
    
    if ((s = socket(AF_INET, SOCK_DGRAM, 0)) == -1) {
        perror("socket");
        exit(1);
    }

    /* We must use a large receive buffer in order to process
       packets quickly enough. */
    if (setsockopt(s, SOL_SOCKET, SO_RCVBUF, &sockbufsize, (int)sizeof(sockbufsize)) != 0) {
        perror("getsockopt");
        exit(1);
    }

    /* Check to see whether we succesfully set SO_RCVBUF. The factor
       of 2 is because when you set SO_RCVBUF, the value that it is
       actually set to is twice the value that you request! */
    int buff_final = 0;
    socklen_t buff_final_len = sizeof buff_final;
    if (getsockopt(s, SOL_SOCKET, SO_RCVBUF, &buff_final, &buff_final_len) != 0) {
        perror("getsockopt");
        exit(1);
    }
    if (buff_final != 2*sockbufsize) {
        fprintf(stderr, "Tried to set SO_RCVBUF to %d, but was only set to %d\n",
                2*sockbufsize, buff_final);
        exit(1);
    }

    /* Now continue with network setup */
    if (bind(s, (struct sockaddr *)&my_addr, sizeof my_addr) != 0) {
        perror("bind");
        exit(1);
    }

    /*
     * Now we can process the packets.
     */
    for (size_t i = 0; i < num_packets; i++) {
        struct sockaddr_in remote_addr;
        socklen_t addrlen = sizeof remote_addr;

        ssize_t len = recvfrom(s, buf, packet_size, 0,
                               (struct sockaddr *)&remote_addr, &addrlen);
        if (len == -1) {
            perror("recvfrom");
        }
        
        
        if (verbose_mode) {
            print_packet(buf, len, i);
        }
        
        /* In check mode, we check to see whether any packets have
           been dropped by using the sequence number in the header. */
        if (check_mode) {
            uint16_t n_samp = ntohs(*(uint16_t *)(buf + 4));
            uint64_t next = be64toh(*(uint64_t *)(buf + 8));
            if (prev == 0)
                prev = next - n_samp;
            if (next != prev + n_samp) {
                fprintf(stderr,
                        "Error: packet: %zu prev: %lx "
                        "next: %lx delta: %ld\n",
                        i, prev, next, next-prev);
            }
            prev = next;
        }
        
        /* Write to file (or stdout). In raw mode we don't write the
           file header, we just write raw packet data. */
        if (fp != NULL) {
            if (raw_mode) {
                fwrite2(buf, sizeof(char), len, fp);
            } else {
                /* For first packet, we need to write the file header.
                   The header contains 32 bytes. The first byte contains
                   the file format version number. The next byte is reserved.
                   The next 4 bytes contain the total number of packets read.
                   The next 10 bytes are reserved. The final 16 bytes
                   contain the header for the first packet. */
                
                if (i == 0) {
                    uint64_t unused_header = 0xefbeadde;
                    uint16_t zero = 0;
                    fwrite2(&zero, sizeof(uint16_t), 1, fp);
                    fwrite2(&num_packets, sizeof(uint32_t), 1, fp);
                    fwrite2(&zero, sizeof(uint16_t), 1, fp);
                    fwrite2(&unused_header, sizeof(uint32_t), 1, fp);
                    fwrite2(&unused_header, sizeof(uint32_t), 1, fp);
                    fwrite2(buf, sizeof(char), 16, fp);
                }
                
                fwrite2(buf+16, sizeof(char), len-16, fp);
            }
        }
    }

    /*
     * Clean up after ourselves
     */

    if (filename != NULL) {
        fclose(fp);
    }
    free(buf);

    return 0;
}

