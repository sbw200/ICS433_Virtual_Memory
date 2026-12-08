/* Replacement policies. They only choose victims; the engine loads and frees pages.
 *
 * FIFO and LRU both keep a "stamp" in every frame and evict the smallest one:
 *   FIFO stamps a frame when its page is loaded, so the oldest load goes first.
 *   LRU also stamps it on every hit, so the least recently used page goes first.
 * Clock gives each page a second chance using its reference bit. */
#include <string.h>
#include "vmsim.h"

int parse_policy(const char *name, Policy *out)
{
    if (strcmp(name, "fifo") == 0) { *out = FIFO; return 0; }
    if (strcmp(name, "lru") == 0) { *out = LRU; return 0; }
    if (strcmp(name, "clock") == 0) { *out = CLOCK; return 0; }
    return fail("policy must be fifo, lru, or clock");
}

const char *policy_name(Policy p)
{
    return p == FIFO ? "fifo" : p == LRU ? "lru" : "clock";
}

/* Called when the page in this frame is used again. */
void policy_hit(Memory *m, int index)
{
    if (m->policy == LRU)
        m->frames[index].stamp = ++m->tick;
    m->frames[index].referenced = 1;
}

/* Called right after a page is loaded into this frame. */
void policy_insert(Memory *m, int index)
{
    m->frames[index].stamp = ++m->tick;
    m->frames[index].referenced = 1;
    if (m->policy == CLOCK)
        m->hand = (index + 1) % m->frame_count;
}

/* Picks the frame to empty. Only called when every frame is in use. */
int policy_victim(Memory *m)
{
    int i, best = 0;

    if (m->policy == CLOCK) {
        /* Skip (and clear) frames whose reference bit is set. This always stops,
         * because after one full turn every bit has been cleared. */
        while (m->frames[m->hand].referenced) {
            m->frames[m->hand].referenced = 0;
            m->hand = (m->hand + 1) % m->frame_count;
        }
        return m->hand;
    }

    for (i = 1; i < m->frame_count; i++)
        if (m->frames[i].stamp < m->frames[best].stamp)
            best = i;
    return best;
}
