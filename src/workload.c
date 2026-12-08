/* Repeatable workloads. Processes take turns in ascending PID order (round robin). */
#include <string.h>
#include "vmsim.h"

#define INTERLEAVING "ascending-PID round robin"

static int check_settings_valid(const WorkloadSettings *s)
{
    int i;
    if (s->process_count <= 0 || s->process_count > MAX_PROCESSES)
        return fail("need between 1 and %d processes", MAX_PROCESSES);
    for (i = 0; i < s->process_count; i++) {
        if (s->counts[i] <= 0)
            return fail("reference counts must be positive integers");
        if (s->hot[i] <= 0)
            return fail("page counts must be positive integers");
        if (s->skewed && s->cold[i] < 0)
            return fail("cold page counts must be nonnegative integers");
    }
    if (s->skewed && !(s->hot_probability >= 0 && s->hot_probability <= 1))
        return fail("hot probability must be between 0 and 1");
    if (!(s->write_probability >= 0 && s->write_probability <= 1))
        return fail("write probability must be between 0 and 1");
    return 0;
}

/* Each turn, every process that still has references left makes one.
 * Cyclic: process p loops over pages 0, 1, ..., hot-1, 0, 1, ...
 * Skewed: with probability hot_probability a random hot page (0 to hot-1),
 *         otherwise a random cold page (hot to hot+cold-1). */
int make_workload(const WorkloadSettings *s, Trace *t)
{
    Rng rng;
    int turn, p, longest = 0;

    trace_init(t);
    if (check_settings_valid(s) != 0)
        return -1;
    rng_seed(&rng, s->seed);

    for (p = 0; p < s->process_count; p++)
        if (s->counts[p] > longest)
            longest = s->counts[p];

    for (turn = 0; turn < longest; turn++) {
        for (p = 0; p < s->process_count; p++) {
            int page;
            char op;
            if (turn >= s->counts[p])
                continue;   /* this process has finished */

            if (!s->skewed)
                page = turn % s->hot[p];
            else if (s->cold[p] == 0 || rng_random(&rng) < s->hot_probability)
                page = rng_below(&rng, s->hot[p]);
            else
                page = s->hot[p] + rng_below(&rng, s->cold[p]);

            op = rng_random(&rng) < s->write_probability ? 'W' : 'R';
            trace_add(t, p + 1, page, op);
        }
    }
    return 0;
}

/* One process: 2 pages, then 8 pages, then back to 2 pages. All reads. */
void phase_change(Trace *t)
{
    int phases[3][2] = {{2, 80}, {8, 160}, {2, 80}};
    int k, i;
    trace_init(t);
    for (k = 0; k < 3; k++)
        for (i = 0; i < phases[k][1]; i++)
            trace_add(t, 1, i % phases[k][0], 'R');
}

/* The classic reference string that shows Belady's anomaly under FIFO. */
void anomaly(Trace *t)
{
    int pages[12] = {1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5};
    int i;
    trace_init(t);
    for (i = 0; i < 12; i++)
        trace_add(t, 1, pages[i], 'R');
}

static void append_list(char *out, size_t size, const char *key, const int *values, int n)
{
    int i;
    size_t len = strlen(out);
    len += (size_t)snprintf(out + len, size - len, "  \"%s\": [", key);
    for (i = 0; i < n && len < size; i++)
        len += (size_t)snprintf(out + len, size - len, i ? ", %d" : "%d", values[i]);
    if (len < size)
        snprintf(out + len, size - len, "],\n");
}

/* The settings saved next to a generated trace, as JSON text. */
void workload_json(const char *name, const WorkloadSettings *s, char *out, size_t size)
{
    char hot_p[32], write_p[32];
    size_t len;

    format_number(s->hot_probability, hot_p, sizeof hot_p);
    format_number(s->write_probability, write_p, sizeof write_p);
    snprintf(out, size, "{\n  \"workload\": \"%s\",\n", name);
    append_list(out, size, "counts", s->counts, s->process_count);
    append_list(out, size, s->skewed ? "hot_pages" : "pages", s->hot, s->process_count);
    if (s->skewed)
        append_list(out, size, "cold_pages", s->cold, s->process_count);
    len = strlen(out);
    if (s->skewed && len < size)
        len += (size_t)snprintf(out + len, size - len, "  \"hot_probability\": %s,\n", hot_p);
    if (len < size)
        snprintf(out + len, size - len,
                 "  \"seed\": %lu,\n  \"write_probability\": %s,\n  \"interleaving\": \"%s\"\n}\n",
                 (unsigned long)s->seed, write_p, INTERLEAVING);
}

static void fill(WorkloadSettings *s, int n, int count, int hot, int cold, int skewed)
{
    int i;
    memset(s, 0, sizeof *s);
    s->process_count = n;
    s->skewed = skewed;
    for (i = 0; i < n; i++) {
        s->counts[i] = count;
        s->hot[i] = hot;
        s->cold[i] = cold;
    }
}

/* Built-in workloads used in the report. */
int preset(const char *name, uint32_t seed, double write_probability, Trace *t,
           char *settings_json, size_t size)
{
    WorkloadSettings s;

    if (strcmp(name, "phase") == 0) {
        phase_change(t);
        snprintf(settings_json, size, "{\n  \"workload\": \"phase\",\n"
                 "  \"phases\": [[2, 80], [8, 160], [2, 80]],\n  \"write_probability\": 0\n}\n");
        return 0;
    }
    if (strcmp(name, "anomaly") == 0) {
        anomaly(t);
        snprintf(settings_json, size, "{\n  \"workload\": \"anomaly\",\n  \"write_probability\": 0\n}\n");
        return 0;
    }

    if (strcmp(name, "locality") == 0)
        fill(&s, 2, 120, 2, 0, 0);
    else if (strcmp(name, "pressure") == 0)
        fill(&s, 3, 120, 6, 0, 0);
    else if (strcmp(name, "skewed") == 0)
        fill(&s, 3, 150, 3, 9, 1);
    else
        return fail("unknown workload '%s'", name);

    s.hot_probability = 0.80;
    s.seed = seed;
    s.write_probability = write_probability;
    if (make_workload(&s, t) != 0)
        return -1;
    workload_json(name, &s, settings_json, size);
    return 0;
}
