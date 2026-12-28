/* btc-lotto fast guesser: the one part of the miner worth compiling.
 *
 * miner.py hands over the first 76 bytes of a block header; this tries nonces on the end of it and
 * hands back the few whose hash starts with enough zeros. miner.py then works each of those out
 * again itself before it believes it, so a mistake in here could never send the pool a bad share.
 * It reads and writes only what it is given: no files, no network, no memory of its own.
 *
 * The installer builds it on the Pi:  gcc -O3 -ffreestanding -nostdlib -shared -fPIC -o fasthash.so fasthash.c
 *
 * Two versions of the same sums: scan_one does one nonce at a time, scan_four does four side by side
 * in the chip's wide (NEON) registers. miner.py times both when it starts and uses the quicker.
 *
 * Shortcuts, all standard: the first 64 bytes of the header never change, so they are hashed once;
 * so are the first three rounds of the second half; and only the last word of the answer is needed to
 * throw a guess away, which is known three rounds before the end. */
#ifndef LANES
#include <stdint.h>
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
#include <arm_neon.h>
#endif

static const uint32_t IV[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                               0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

#define ROR32(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static uint32_t word(const uint8_t *p)              /* big-endian, as SHA-256 reads it */
{
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint32_t swap(uint32_t x)
{
    return __builtin_bswap32(x);
}

/* The sums that never change for one header: s = the state after its first 64 bytes, r = that same
 * state three rounds into the second half (as far as it goes before the nonce comes in). */
static void begin(const uint8_t *head, uint32_t *s, uint32_t *r)
{
    uint32_t w[64], v[8];
    for (int i = 0; i < 16; i++)
        w[i] = word(head + 4 * i);
    for (int i = 16; i < 64; i++)
        w[i] = w[i - 16] + w[i - 7] + (ROR32(w[i - 15], 7) ^ ROR32(w[i - 15], 18) ^ (w[i - 15] >> 3))
             + (ROR32(w[i - 2], 17) ^ ROR32(w[i - 2], 19) ^ (w[i - 2] >> 10));
    for (int i = 0; i < 8; i++)
        v[i] = IV[i];
    for (int i = 0; i < 64 + 3; i++) {
        if (i == 64)
            for (int j = 0; j < 8; j++)
                v[j] = s[j] = v[j] + IV[j];
        uint32_t x = i < 64 ? w[i] : word(head + 4 * (i - 48));
        uint32_t t = v[7] + (ROR32(v[4], 6) ^ ROR32(v[4], 11) ^ ROR32(v[4], 25))
                   + ((v[4] & v[5]) ^ (~v[4] & v[6])) + K[i & 63] + x;
        uint32_t u = (ROR32(v[0], 2) ^ ROR32(v[0], 13) ^ ROR32(v[0], 22))
                   + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
        for (int j = 7; j > 0; j--)
            v[j] = v[j - 1];
        v[4] += t;
        v[0] = t + u;
    }
    for (int i = 0; i < 8; i++)
        r[i] = v[i];
}

/* ---- the same code twice: once for one nonce at a time, once for four ---- */
#define LANES 1
#define T uint32_t
#define NAME scan_one
#define ALL(x) ((uint32_t)(x))
#define ROR(x, n) ROR32(x, n)
#define CH(e, f, g) ((g) ^ ((e) & ((f) ^ (g))))
#include __FILE__
#undef LANES
#undef T
#undef NAME
#undef ALL
#undef ROR
#undef CH

typedef uint32_t four __attribute__((vector_size(16)));
typedef uint64_t pair __attribute__((vector_size(16)));
#define LANES 4
#define T four
#define NAME scan_four
#define ALL(x) ((four){(uint32_t)(x), (uint32_t)(x), (uint32_t)(x), (uint32_t)(x)})
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
#define ROR(x, n) ((four)vsriq_n_u32(vshlq_n_u32((uint32x4_t)(x), 32 - (n)), (uint32x4_t)(x), n))
#define CH(e, f, g) ((four)vbslq_u32((uint32x4_t)(e), (uint32x4_t)(f), (uint32x4_t)(g)))
#else
#define ROR(x, n) ROR32(x, n)
#define CH(e, f, g) ((g) ^ ((e) & ((f) ^ (g))))
#endif
#include __FILE__

#else   /* ---------------- the sums themselves, for LANES nonces at once ---------------- */

#undef MAJ
#undef W
#undef ROUND
#undef EIGHT
#define MAJ(a, b, c) CH((a) ^ (b), c, b)
#define W(i) (w[(i) & 15] += w[((i) + 9) & 15] + (ROR(w[((i) + 1) & 15], 7) ^ ROR(w[((i) + 1) & 15], 18) ^ (w[((i) + 1) & 15] >> 3)) \
              + (ROR(w[((i) + 14) & 15], 17) ^ ROR(w[((i) + 14) & 15], 19) ^ (w[((i) + 14) & 15] >> 10)))
#define ROUND(a, b, c, d, e, f, g, h, i) do {                                       \
        T t = h + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + CH(e, f, g)               \
              + ((i) < 16 ? w[(i) & 15] : W(i)) + ALL(K[i]);                        \
        d += t;                                                                     \
        h = t + (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + MAJ(a, b, c);               \
    } while (0)
#define EIGHT(i)                                                                    \
    ROUND(a, b, c, d, e, f, g, h, (i));     ROUND(h, a, b, c, d, e, f, g, (i) + 1); \
    ROUND(g, h, a, b, c, d, e, f, (i) + 2); ROUND(f, g, h, a, b, c, d, e, (i) + 3); \
    ROUND(e, f, g, h, a, b, c, d, (i) + 4); ROUND(d, e, f, g, h, a, b, c, (i) + 5); \
    ROUND(c, d, e, f, g, h, a, b, (i) + 6); ROUND(b, c, d, e, f, g, h, a, (i) + 7)

/* Try `count` nonces from `start` (count must be a multiple of LANES). Any whose hash's last word has
 * no bits in common with `mask` goes in found[], at most `room` of them. Returns how many. */
uint32_t NAME(const uint8_t *head, uint32_t start, uint32_t count, uint32_t mask, uint32_t *found, uint32_t room)
{
    uint32_t s[8], r[8], n = 0;
    const uint32_t m0 = word(head + 64), m1 = word(head + 68), m2 = word(head + 72);
    begin(head, s, r);
    for (uint32_t k = 0; k < count; k += LANES) {
        T w[16], a, b, c, d, e, f, g, h;
        /* first hash, second half: three words of header, the nonce, then fixed padding */
        w[0] = ALL(m0); w[1] = ALL(m1); w[2] = ALL(m2);
#if LANES == 1
        w[3] = swap(start + k);
#else
        w[3] = (four){swap(start + k), swap(start + k + 1), swap(start + k + 2), swap(start + k + 3)};
#endif
        w[4] = ALL(0x80000000);
        w[5] = w[6] = w[7] = w[8] = w[9] = w[10] = w[11] = w[12] = w[13] = w[14] = ALL(0);
        w[15] = ALL(640);
        a = ALL(r[0]); b = ALL(r[1]); c = ALL(r[2]); d = ALL(r[3]);
        e = ALL(r[4]); f = ALL(r[5]); g = ALL(r[6]); h = ALL(r[7]);
        /* rounds 0-2 are done: r[] is already in step with round 3 */
        ROUND(a, b, c, d, e, f, g, h, 3); ROUND(h, a, b, c, d, e, f, g, 4); ROUND(g, h, a, b, c, d, e, f, 5);
        ROUND(f, g, h, a, b, c, d, e, 6); ROUND(e, f, g, h, a, b, c, d, 7);
        ROUND(d, e, f, g, h, a, b, c, 8); ROUND(c, d, e, f, g, h, a, b, 9); ROUND(b, c, d, e, f, g, h, a, 10);
        EIGHT(11); EIGHT(19); EIGHT(27); EIGHT(35); EIGHT(43); EIGHT(51);
        ROUND(a, b, c, d, e, f, g, h, 59); ROUND(h, a, b, c, d, e, f, g, 60); ROUND(g, h, a, b, c, d, e, f, 61);
        ROUND(f, g, h, a, b, c, d, e, 62); ROUND(e, f, g, h, a, b, c, d, 63);
        /* five rounds since the names last lined up, so the state now starts at d */
        w[0] = d + ALL(s[0]); w[1] = e + ALL(s[1]); w[2] = f + ALL(s[2]); w[3] = g + ALL(s[3]);
        w[4] = h + ALL(s[4]); w[5] = a + ALL(s[5]); w[6] = b + ALL(s[6]); w[7] = c + ALL(s[7]);
        /* second hash: those eight words and fixed padding */
        w[8] = ALL(0x80000000);
        w[9] = w[10] = w[11] = w[12] = w[13] = w[14] = ALL(0);
        w[15] = ALL(256);
        a = ALL(IV[0]); b = ALL(IV[1]); c = ALL(IV[2]); d = ALL(IV[3]);
        e = ALL(IV[4]); f = ALL(IV[5]); g = ALL(IV[6]); h = ALL(IV[7]);
        EIGHT(0); EIGHT(8); EIGHT(16); EIGHT(24); EIGHT(32); EIGHT(40); EIGHT(48);
        ROUND(a, b, c, d, e, f, g, h, 56); ROUND(h, a, b, c, d, e, f, g, 57); ROUND(g, h, a, b, c, d, e, f, 58);
        ROUND(f, g, h, a, b, c, d, e, 59); ROUND(e, f, g, h, a, b, c, d, 60);
        h = (h + ALL(IV[7])) & ALL(mask);           /* round 60 decides the last word of the answer */
#if LANES == 1
        if (!h && n < room)
            found[n++] = start + k;
#else
        pair hit = (pair)(h == ALL(0));
        if (__builtin_expect((hit[0] | hit[1]) != 0, 0))
            for (int i = 0; i < LANES; i++)
                if (!h[i] && n < room)
                    found[n++] = start + k + i;
#endif
    }
    return n;
}
#endif
