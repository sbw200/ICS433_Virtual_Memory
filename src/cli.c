/* Command line interface. Run "vmsim --help" for the commands.
 * Every option is checked before anything is simulated or written. */
#include <errno.h>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "vmsim.h"

#ifdef _WIN32
#define DEFAULT_PYTHON "python"
#else
#define DEFAULT_PYTHON "python3"
#endif

#define MAX_FRAME_COUNTS 256

/* Set by the tests: no console output and no charts. */
int cli_quiet = 0;

static void say(const char *format, ...)
{
    va_list args;
    if (cli_quiet)
        return;
    va_start(args, format);
    vprintf(format, args);
    va_end(args);
}

static const char *USAGE =
    "usage: vmsim <command> [options]\n"
    "\n"
    "commands:\n"
    "  generate  write a reproducible trace (CSV) and its settings (JSON)\n"
    "    --workload locality|pressure|phase|anomaly|skewed|custom|custom-skewed  (required)\n"
    "    --out FILE.csv  (required)\n"
    "    --seed N                  random seed (default 11)\n"
    "    --write-probability P     chance a reference is a write (default 0.30)\n"
    "    --counts N [N ...]        custom: references per process\n"
    "    --pages N [N ...]         custom: pages each process loops over;\n"
    "                              custom-skewed: hot pages per process\n"
    "    --cold-pages N [N ...]    custom-skewed: cold pages per process\n"
    "    --hot-probability P       custom-skewed: chance of a hot page (default 0.80)\n"
    "\n"
    "  run       simulate one policy and save all logs\n"
    "    --trace FILE.csv --frames N --policy fifo|lru|clock  (required)\n"
    "    --out DIR                 (default results/run)\n"
    "    --show-steps              print every step\n"
    "    --plot                    also draw pressure.png (uses Python + matplotlib)\n"
    "    --window N                working-set window (default 20)\n"
    "    --threshold T             window fault rate for a warning (default 0.50)\n"
    "\n"
    "  compare   run FIFO, LRU and Clock on one trace for several frame counts\n"
    "    --trace FILE.csv  (required)\n"
    "    --frames N [N ...]        (default 2 3 4 8)\n"
    "    --out DIR                 (default results/comparison)\n"
    "    --window N  --threshold T\n"
    "\n"
    "  bench     time the simulator (best of five runs)\n"
    "    --trace FILE.csv  (required)  --out FILE.csv (default results/benchmark.csv)\n";

typedef struct {
    const char *command;
    const char *trace;
    const char *out;
    const char *workload;
    Policy policy;
    int has_policy;
    int frames[MAX_FRAME_COUNTS];
    int frame_count;
    int counts[MAX_PROCESSES], count_n;
    int pages[MAX_PROCESSES], page_n;
    int cold[MAX_PROCESSES], cold_n;
    uint32_t seed;
    double write_probability;
    double hot_probability;
    int window;
    double threshold;
    int show_steps;
    int plot;
} Options;

/* ---------- reading option values ---------- */

static int parse_int(const char *option, const char *text, long min, long max, long *out)
{
    char *end;
    long value;
    errno = 0;
    value = strtol(text, &end, 10);
    if (*text == '\0' || *end != '\0' || errno != 0 || value < min || value > max) {
        if (min == 1)
            return fail("argument %s: must be a positive integer", option);
        if (min == 0)
            return fail("argument %s: must be a nonnegative integer", option);
        return fail("argument %s: must be an integer", option);
    }
    *out = value;
    return 0;
}

static int parse_number(const char *option, const char *text, double *out)
{
    char *end;
    double value = strtod(text, &end);
    if (*text == '\0' || *end != '\0' || !isfinite(value))
        return fail("argument %s: must be a number", option);
    *out = value;
    return 0;
}

/* Reads the values after a list option such as --counts 5 5 5. */
static int parse_list(int argc, char **argv, int *i, long min, int *values, int *n, int limit)
{
    const char *option = argv[*i];
    long value;
    *n = 0;
    while (*i + 1 < argc && strncmp(argv[*i + 1], "--", 2) != 0) {
        if (*n == limit)
            return fail("argument %s: at most %d values", option, limit);
        if (parse_int(option, argv[++*i], min, 2147483647L, &value) != 0)
            return -1;
        values[(*n)++] = (int)value;
    }
    if (*n == 0)
        return fail("argument %s: expected at least one value", option);
    return 0;
}

/* Which options each command accepts: g = generate, r = run, c = compare, b = bench. */
static const struct { const char *name; const char *commands; } OPTIONS[] = {
    {"--trace", "rcb"}, {"--frames", "rc"}, {"--policy", "r"}, {"--out", "grcb"},
    {"--show-steps", "r"}, {"--plot", "r"}, {"--window", "rc"}, {"--threshold", "rc"},
    {"--workload", "g"}, {"--seed", "g"}, {"--write-probability", "g"}, {"--counts", "g"},
    {"--pages", "g"}, {"--cold-pages", "g"}, {"--hot-probability", "g"},
};

static int allowed(const char *command, const char *option)
{
    size_t k;
    for (k = 0; k < sizeof OPTIONS / sizeof OPTIONS[0]; k++)
        if (strcmp(OPTIONS[k].name, option) == 0)
            return strchr(OPTIONS[k].commands, command[0]) != NULL;
    return 0;
}

static int parse_options(int argc, char **argv, Options *o)
{
    int i;
    long value;

    memset(o, 0, sizeof *o);
    o->command = argv[1];
    o->seed = 11;
    o->write_probability = 0.30;
    o->hot_probability = 0.80;
    o->window = DEFAULT_WINDOW;
    o->threshold = DEFAULT_THRESHOLD;

    for (i = 2; i < argc; i++) {
        const char *name = argv[i];
        const char *text;

        if (!allowed(o->command, name))
            return fail("unrecognized argument for %s: %s", o->command, name);
        if (strcmp(name, "--show-steps") == 0) { o->show_steps = 1; continue; }
        if (strcmp(name, "--plot") == 0) { o->plot = 1; continue; }

        if (strcmp(name, "--counts") == 0) {
            if (parse_list(argc, argv, &i, 1, o->counts, &o->count_n, MAX_PROCESSES) != 0) return -1;
            continue;
        }
        if (strcmp(name, "--pages") == 0) {
            if (parse_list(argc, argv, &i, 1, o->pages, &o->page_n, MAX_PROCESSES) != 0) return -1;
            continue;
        }
        if (strcmp(name, "--cold-pages") == 0) {
            if (parse_list(argc, argv, &i, 0, o->cold, &o->cold_n, MAX_PROCESSES) != 0) return -1;
            continue;
        }
        if (strcmp(name, "--frames") == 0 && o->command[0] == 'c') {
            if (parse_list(argc, argv, &i, 1, o->frames, &o->frame_count, MAX_FRAME_COUNTS) != 0) return -1;
            continue;
        }

        /* Every other option takes exactly one value. */
        if (i + 1 >= argc)
            return fail("argument %s: expected one value", name);
        text = argv[++i];

        if (strcmp(name, "--trace") == 0) o->trace = text;
        else if (strcmp(name, "--out") == 0) o->out = text;
        else if (strcmp(name, "--workload") == 0) o->workload = text;
        else if (strcmp(name, "--policy") == 0) {
            if (parse_policy(text, &o->policy) != 0)
                return fail("argument --policy: must be fifo, lru or clock");
            o->has_policy = 1;
        } else if (strcmp(name, "--frames") == 0) {
            if (parse_int(name, text, 1, 1000000, &value) != 0) return -1;
            o->frames[0] = (int)value;
            o->frame_count = 1;
        } else if (strcmp(name, "--window") == 0) {
            if (parse_int(name, text, 1, 1000000, &value) != 0) return -1;
            o->window = (int)value;
        } else if (strcmp(name, "--seed") == 0) {
            if (parse_int(name, text, 0, 2147483647L, &value) != 0) return -1;
            o->seed = (uint32_t)value;
        } else if (strcmp(name, "--threshold") == 0) {
            if (parse_number(name, text, &o->threshold) != 0 || !(o->threshold > 0 && o->threshold <= 1))
                return fail("argument --threshold: must be a number greater than 0 and at most 1");
        } else if (strcmp(name, "--write-probability") == 0) {
            if (parse_number(name, text, &o->write_probability) != 0
                || o->write_probability < 0 || o->write_probability > 1)
                return fail("argument --write-probability: must be a probability from 0 to 1");
        } else if (strcmp(name, "--hot-probability") == 0) {
            if (parse_number(name, text, &o->hot_probability) != 0
                || o->hot_probability < 0 || o->hot_probability > 1)
                return fail("argument --hot-probability: must be a probability from 0 to 1");
        }
    }

    /* Required options. */
    if (o->command[0] != 'g' && o->trace == NULL)
        return fail("the following argument is required: --trace");
    if (strcmp(o->command, "run") == 0) {
        if (o->frame_count == 0) return fail("the following argument is required: --frames");
        if (!o->has_policy) return fail("the following argument is required: --policy");
        if (o->out == NULL) o->out = "results/run";
    }
    if (strcmp(o->command, "compare") == 0) {
        if (o->frame_count == 0) {
            int defaults[4] = {2, 3, 4, 8};
            memcpy(o->frames, defaults, sizeof defaults);
            o->frame_count = 4;
        }
        if (o->out == NULL) o->out = "results/comparison";
    }
    if (strcmp(o->command, "bench") == 0 && o->out == NULL)
        o->out = "results/benchmark.csv";
    if (strcmp(o->command, "generate") == 0) {
        if (o->workload == NULL) return fail("the following argument is required: --workload");
        if (o->out == NULL) return fail("the following argument is required: --out");
    }
    return 0;
}

/* ---------- charts (drawn by visualize.py) ---------- */

static void draw_chart(const char *kind, const char *dir)
{
    char command[1300];
    const char *python = getenv("VMSIM_PYTHON");
    if (cli_quiet)
        return;
    if (python == NULL)
        python = DEFAULT_PYTHON;
    snprintf(command, sizeof command, "%s visualize.py %s \"%s\"", python, kind, dir);
    fflush(stdout);
    if (system(command) != 0)
        say("Chart not created (needs Python with matplotlib). Run: python visualize.py %s %s\n",
               kind, dir);
}

/* ---------- generate ---------- */

static int ends_with_csv(const char *path)
{
    size_t n = strlen(path);
    const char *end = path + n - 4;
    return n >= 4 && end[0] == '.' && (end[1] | 32) == 'c' && (end[2] | 32) == 's' && (end[3] | 32) == 'v';
}

static int make_parent_dir(const char *path)
{
    char dir[1024];
    char *slash;
    snprintf(dir, sizeof dir, "%s", path);
    slash = strrchr(dir, '/');
    if (strrchr(dir, '\\') > slash)
        slash = strrchr(dir, '\\');
    if (slash == NULL || slash == dir)
        return 0;
    *slash = '\0';
    return make_dirs(dir);
}

static int build_workload(const Options *o, Trace *t, char *settings, size_t size)
{
    WorkloadSettings s;
    int custom = strcmp(o->workload, "custom") == 0;
    int skewed = strcmp(o->workload, "custom-skewed") == 0;
    int i;

    if (!custom && !skewed) {
        if (o->count_n || o->page_n || o->cold_n)
            return fail("--counts, --pages and --cold-pages apply only to custom workloads");
        return preset(o->workload, o->seed, o->write_probability, t, settings, size);
    }

    if (custom && (o->count_n == 0 || o->page_n == 0))
        return fail("custom workload requires --counts and --pages");
    if (custom && o->cold_n)
        return fail("--cold-pages applies only to custom-skewed workloads");
    if (skewed && (o->count_n == 0 || o->page_n == 0 || o->cold_n == 0))
        return fail("custom-skewed workload requires --counts, --pages and --cold-pages");
    if (o->page_n != o->count_n || (skewed && o->cold_n != o->count_n))
        return fail("give one --counts, --pages (and --cold-pages) value per process");

    memset(&s, 0, sizeof s);
    s.process_count = o->count_n;
    s.skewed = skewed;
    for (i = 0; i < o->count_n; i++) {
        s.counts[i] = o->counts[i];
        s.hot[i] = o->pages[i];
        s.cold[i] = skewed ? o->cold[i] : 0;
    }
    s.hot_probability = o->hot_probability;
    s.write_probability = o->write_probability;
    s.seed = o->seed;
    if (make_workload(&s, t) != 0)
        return -1;
    workload_json(o->workload, &s, settings, size);
    return 0;
}

static int command_generate(const Options *o)
{
    Trace t;
    char settings[4096], json_path[1024];
    FILE *f;

    if (!ends_with_csv(o->out))
        return fail("trace output must use .csv extension");
    if (build_workload(o, &t, settings, sizeof settings) != 0)
        return -1;
    if (make_parent_dir(o->out) != 0 || write_trace(o->out, &t) != 0) {
        trace_free(&t);
        return -1;
    }

    /* traces/x.csv -> traces/x.json */
    snprintf(json_path, sizeof json_path, "%s", o->out);
    strcpy(json_path + strlen(json_path) - 4, ".json");
    f = fopen(json_path, "wb");
    if (f == NULL) {
        trace_free(&t);
        return fail("cannot write '%s'", json_path);
    }
    fputs(settings, f);
    fclose(f);

    say("Saved %d references to %s\n", t.count, o->out);
    trace_free(&t);
    return 0;
}

/* ---------- run ---------- */

static int command_run(const Options *o, const Trace *t)
{
    RunResult r;
    if (simulate(t, o->frames[0], o->policy, o->window, o->threshold, &r) != 0)
        return -1;
    if (save_run(&r, o->out, o->trace) != 0) {
        free_result(&r);
        return -1;
    }
    if (o->plot)
        draw_chart("pressure", o->out);
    if (!cli_quiet) {
        print_summary(&r);
        if (o->show_steps)
            print_steps(stdout, &r);
    }
    say("Output: %s\n", o->out);
    free_result(&r);
    return 0;
}

/* ---------- compare ---------- */

static int compare_ints(const void *a, const void *b)
{
    int x = *(const int *)a, y = *(const int *)b;
    return (x > y) - (x < y);
}

static int command_compare(const Options *o, const Trace *t)
{
    static const Policy POLICIES[3] = {FIFO, LRU, CLOCK};
    int frames[MAX_FRAME_COUNTS], n = 0, i, k, increases = 0;
    Summary *rows;
    char path[1100];
    FILE *csv, *json;

    /* Sorted, without repeats. */
    memcpy(frames, o->frames, sizeof(int) * (size_t)o->frame_count);
    qsort(frames, (size_t)o->frame_count, sizeof(int), compare_ints);
    for (i = 0; i < o->frame_count; i++)
        if (i == 0 || frames[i] != frames[n - 1])
            frames[n++] = frames[i];

    if (check_settings(o->window, o->threshold) != 0 || make_dirs(o->out) != 0)
        return -1;
    rows = xcalloc((size_t)n * 3, sizeof(Summary));
    for (i = 0; i < n; i++) {
        for (k = 0; k < 3; k++) {
            RunResult r;
            if (simulate(t, frames[i], POLICIES[k], o->window, o->threshold, &r) != 0) {
                free(rows);
                return -1;
            }
            snprintf(path, sizeof path, "%s/%s_F%d", o->out, policy_name(POLICIES[k]), frames[i]);
            if (save_run(&r, path, o->trace) != 0) {
                free_result(&r);
                free(rows);
                return -1;
            }
            rows[i * 3 + k] = r.summary;
            free_result(&r);
        }
    }

    snprintf(path, sizeof path, "%s/comparison.csv", o->out);
    csv = fopen(path, "wb");
    snprintf(path, sizeof path, "%s/fifo_anomalies.json", o->out);
    json = fopen(path, "wb");
    if (csv == NULL || json == NULL) {
        if (csv) fclose(csv);
        if (json) fclose(json);
        free(rows);
        return fail("cannot write results in '%s'", o->out);
    }
    write_summary_header(csv);
    for (i = 0; i < n * 3; i++) {
        write_summary_row(csv, &rows[i]);
        say("%-5s F=%3d faults=%5ld hits=%5ld\n", policy_name(rows[i].policy), rows[i].frames,
               rows[i].total.faults, rows[i].total.hits);
    }
    fclose(csv);

    /* Belady check: does FIFO fault more with more frames (adjacent tested sizes only)? */
    fprintf(json, "{\n  \"interpretation\": \"Observed fault increases at adjacent tested frame counts only.\",\n"
                  "  \"increases\": [");
    for (i = 1; i < n; i++) {
        const Summary *a = &rows[(i - 1) * 3], *b = &rows[i * 3];
        if (b->total.faults > a->total.faults) {
            fprintf(json, "%s\n    {\"smaller_frames\": %d, \"larger_frames\": %d, "
                          "\"smaller_faults\": %ld, \"larger_faults\": %ld}",
                    increases ? "," : "", a->frames, b->frames, a->total.faults, b->total.faults);
            increases++;
        }
    }
    fprintf(json, increases ? "\n  ]\n}\n" : "]\n}\n");
    fclose(json);

    say("FIFO fault-count increases: %d\n", increases);
    for (i = 1; i < n; i++) {
        const Summary *a = &rows[(i - 1) * 3], *b = &rows[i * 3];
        if (b->total.faults > a->total.faults)
            say("  %d frames: %ld faults -> %d frames: %ld faults\n",
                   a->frames, a->total.faults, b->frames, b->total.faults);
    }
    free(rows);
    draw_chart("compare", o->out);
    say("Output: %s\n", o->out);
    return 0;
}

/* ---------- bench ---------- */

static double now_seconds(void)
{
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static int command_bench(const Options *o, const Trace *t)
{
    static const Policy POLICIES[3] = {FIFO, LRU, CLOCK};
    static const int FRAMES[2] = {4, 16};
    FILE *f;
    int k, j, run;

    if (make_parent_dir(o->out) != 0)
        return -1;
    f = fopen(o->out, "wb");
    if (f == NULL)
        return fail("cannot write '%s'", o->out);
    fprintf(f, "policy,frames,references,best_seconds,references_per_second\n");
    for (k = 0; k < 3; k++) {
        for (j = 0; j < 2; j++) {
            double best = 1e30;
            for (run = 0; run < 5; run++) {
                RunResult r;
                double start = now_seconds(), elapsed;
                simulate(t, FRAMES[j], POLICIES[k], DEFAULT_WINDOW, DEFAULT_THRESHOLD, &r);
                elapsed = now_seconds() - start;
                free_result(&r);
                if (elapsed < best)
                    best = elapsed;
            }
            if (best <= 0)
                best = 1e-7;
            fprintf(f, "%s,%d,%d,%.6f,%.0f\n", policy_name(POLICIES[k]), FRAMES[j], t->count,
                    best, t->count / best);
            say("%-5s F=%2d best=%.6f s (%.0f references/s)\n", policy_name(POLICIES[k]),
                   FRAMES[j], best, t->count / best);
        }
    }
    fclose(f);
    say("Output: %s\n", o->out);
    return 0;
}

/* ---------- main ---------- */

int cli_main(int argc, char **argv)
{
    Options o;
    Trace t;
    int i, status;

    if (argc < 2 || strcmp(argv[1], "--help") == 0 || strcmp(argv[1], "-h") == 0) {
        fputs(USAGE, argc < 2 ? stderr : stdout);
        return argc < 2 ? 2 : 0;
    }
    for (i = 2; i < argc; i++) {
        if (strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
            fputs(USAGE, stdout);
            return 0;
        }
    }
    if (strcmp(argv[1], "generate") != 0 && strcmp(argv[1], "run") != 0
        && strcmp(argv[1], "compare") != 0 && strcmp(argv[1], "bench") != 0) {
        fprintf(stderr, "vmsim: error: unknown command '%s' (use generate, run, compare or bench)\n", argv[1]);
        return 2;
    }

    if (parse_options(argc, argv, &o) != 0) {
        if (!cli_quiet)
            fprintf(stderr, "vmsim %s: error: %s\n", argv[1], vm_error);
        return 2;
    }

    if (strcmp(o.command, "generate") == 0) {
        status = command_generate(&o);
    } else if (read_trace(o.trace, &t) != 0) {
        status = -1;
    } else {
        if (strcmp(o.command, "run") == 0)
            status = command_run(&o, &t);
        else if (strcmp(o.command, "compare") == 0)
            status = command_compare(&o, &t);
        else
            status = command_bench(&o, &t);
        trace_free(&t);
    }

    if (status != 0) {
        if (!cli_quiet)
            fprintf(stderr, "vmsim %s: error: %s\n", o.command, vm_error);
        return 2;
    }
    return 0;
}
