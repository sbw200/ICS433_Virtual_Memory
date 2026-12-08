/* Mersenne Twister (MT19937) random numbers.
 * This is the generator Python's random module uses, seeded the same way, so a seed
 * gives exactly the same traces as the earlier Python version of this project. */
#include "vmsim.h"

#define N 624
#define M 397
#define UPPER 0x80000000UL
#define LOWER 0x7fffffffUL

void rng_seed(Rng *r, uint32_t seed)
{
    uint32_t *mt = r->mt;
    int i, k;

    mt[0] = 19650218UL;
    for (i = 1; i < N; i++)
        mt[i] = 1812433253UL * (mt[i - 1] ^ (mt[i - 1] >> 30)) + (uint32_t)i;

    /* Mix the seed in (the reference "init_by_array" with a one-number key). */
    i = 1;
    for (k = N; k > 0; k--) {
        mt[i] = (mt[i] ^ ((mt[i - 1] ^ (mt[i - 1] >> 30)) * 1664525UL)) + seed;
        i++;
        if (i >= N) { mt[0] = mt[N - 1]; i = 1; }
    }
    for (k = N - 1; k > 0; k--) {
        mt[i] = (mt[i] ^ ((mt[i - 1] ^ (mt[i - 1] >> 30)) * 1566083941UL)) - (uint32_t)i;
        i++;
        if (i >= N) { mt[0] = mt[N - 1]; i = 1; }
    }
    mt[0] = 0x80000000UL;
    r->index = N;
}

static uint32_t next_number(Rng *r)
{
    static const uint32_t mag01[2] = {0, 0x9908b0dfUL};
    uint32_t *mt = r->mt;
    uint32_t y;
    int k;

    if (r->index >= N) {   /* refill all 624 numbers at once */
        for (k = 0; k < N - M; k++) {
            y = (mt[k] & UPPER) | (mt[k + 1] & LOWER);
            mt[k] = mt[k + M] ^ (y >> 1) ^ mag01[y & 1];
        }
        for (; k < N - 1; k++) {
            y = (mt[k] & UPPER) | (mt[k + 1] & LOWER);
            mt[k] = mt[k + (M - N)] ^ (y >> 1) ^ mag01[y & 1];
        }
        y = (mt[N - 1] & UPPER) | (mt[0] & LOWER);
        mt[N - 1] = mt[M - 1] ^ (y >> 1) ^ mag01[y & 1];
        r->index = 0;
    }

    y = mt[r->index++];
    y ^= y >> 11;
    y ^= (y << 7) & 0x9d2c5680UL;
    y ^= (y << 15) & 0xefc60000UL;
    y ^= y >> 18;
    return y;
}

double rng_random(Rng *r)
{
    uint32_t a = next_number(r) >> 5;
    uint32_t b = next_number(r) >> 6;
    return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0);
}

int rng_below(Rng *r, int n)
{
    int bits = 0;
    uint32_t value;

    while (bits < 31 && (n >> bits) != 0)
        bits++;
    do {
        value = next_number(r) >> (32 - bits);   /* try again if it is too big */
    } while (value >= (uint32_t)n);
    return (int)value;
}
