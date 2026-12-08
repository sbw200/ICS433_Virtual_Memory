/* CSV/JSON result files and a readable frame-by-frame trace. */
#define _POSIX_C_SOURCE 200809L   /* for mkdir() on Linux when compiling with -std=c11 */
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include "vmsim.h"

#ifdef _WIN32
#include <direct.h>
#define MKDIR(path) _mkdir(path)
#else
#define MKDIR(path) mkdir(path, 0777)
#endif

/* Shortest text that reads back as the same number, e.g. 0.375 or 0.4013333333333333. */
void format_number(double value, char *out, size_t size)
{
    int precision;
    for (precision = 1; precision <= 17; precision++) {
        snprintf(out, size, "%.*g", precision, value);
        if (strtod(out, NULL) == value)
            return;
    }
}

/* Like "mkdir -p": creates the folder and any missing parent folders. */
int make_dirs(const char *path)
{
    char buffer[1024];
    struct stat info;
    size_t i;

    if (strlen(path) >= sizeof buffer)
        return fail("path is too long: %s", path);
    strcpy(buffer, path);
    for (i = 1; buffer[i]; i++) {
        if ((buffer[i] == '/' || buffer[i] == '\\') && buffer[i - 1] != ':') {
            char saved = buffer[i];
            buffer[i] = '\0';
            if (MKDIR(buffer) != 0 && errno != EEXIST)
                return fail("cannot create folder '%s'", buffer);
            buffer[i] = saved;
        }
    }
    if (MKDIR(buffer) != 0 && errno != EEXIST)
        return fail("cannot create folder '%s'", buffer);
    if (stat(buffer, &info) != 0 || !S_ISDIR(info.st_mode))
        return fail("'%s' is not a folder", buffer);
    return 0;
}

static FILE *open_in(const char *dir, const char *name)
{
    char path[1100];
    FILE *f;
    snprintf(path, sizeof path, "%s/%s", dir, name);
    f = fopen(path, "wb");
    if (f == NULL)
        fail("cannot write '%s'", path);
    return f;
}

static const char *number_or(double value, int valid, const char *missing, char *buffer)
{
    if (!valid)
        return missing;
    format_number(value, buffer, 32);
    return buffer;
}

/* The fields of summary.csv, in order. Used by `run` and `compare`. */
void write_summary_header(FILE *f)
{
    fprintf(f, "policy,frames,references,hits,faults,page_ins,eviction_writebacks,"
               "completion_flushes,hit_rate,fault_rate,window,fault_threshold,mean_utilization,"
               "peak_utilization,warning_reference_steps,warning_on_transitions,final_occupied_frames\n");
}

void write_summary_row(FILE *f, const Summary *s)
{
    char a[32], b[32], c[32], d[32], e[32];
    int valid = s->total.references > 0;
    fprintf(f, "%s,%d,%ld,%ld,%ld,%ld,%ld,%ld,%s,%s,%d,%s,%s,%s,%d,%d,%d\n",
            policy_name(s->policy), s->frames, s->total.references, s->total.hits,
            s->total.faults, s->total.page_ins, s->total.eviction_writebacks,
            s->total.completion_flushes,
            number_or((double)s->total.hits / (valid ? s->total.references : 1), valid, "N/A", a),
            number_or((double)s->total.faults / (valid ? s->total.references : 1), valid, "N/A", b),
            s->window, number_or(s->threshold, 1, "", c),
            number_or(s->mean_utilization, valid, "N/A", d),
            number_or(s->peak_utilization, valid, "N/A", e),
            s->warning_reference_steps, s->warning_on_transitions, s->final_occupied_frames);
}

/* Reads a small text file (the workload settings saved next to a trace). */
static char *read_text(const char *path)
{
    FILE *f = fopen(path, "rb");
    char *text;
    long size;
    if (f == NULL)
        return NULL;
    fseek(f, 0, SEEK_END);
    size = ftell(f);
    fseek(f, 0, SEEK_SET);
    text = xmalloc((size_t)size + 1);
    size = (long)fread(text, 1, (size_t)size, f);
    text[size] = '\0';
    fclose(f);
    while (size > 0 && (text[size - 1] == '\n' || text[size - 1] == '\r'))
        text[--size] = '\0';
    return text;
}

static void write_summary_json(FILE *f, const RunResult *r, const char *trace_path)
{
    const Summary *s = &r->summary;
    int valid = s->total.references > 0;
    char a[32], b[32], c[32], d[32], e[32], sidecar[1100];
    const char *name = trace_path;
    const char *p;
    char *settings;
    size_t len;

    for (p = trace_path; *p; p++)
        if (*p == '/' || *p == '\\')
            name = p + 1;

    fprintf(f, "{\n  \"policy\": \"%s\",\n  \"frames\": %d,\n  \"references\": %ld,\n"
               "  \"hits\": %ld,\n  \"faults\": %ld,\n  \"page_ins\": %ld,\n"
               "  \"eviction_writebacks\": %ld,\n  \"completion_flushes\": %ld,\n"
               "  \"hit_rate\": %s,\n  \"fault_rate\": %s,\n  \"window\": %d,\n"
               "  \"fault_threshold\": %s,\n  \"mean_utilization\": %s,\n"
               "  \"peak_utilization\": %s,\n  \"warning_reference_steps\": %d,\n"
               "  \"warning_on_transitions\": %d,\n  \"final_occupied_frames\": %d,\n",
            policy_name(s->policy), s->frames, s->total.references, s->total.hits,
            s->total.faults, s->total.page_ins, s->total.eviction_writebacks,
            s->total.completion_flushes,
            number_or((double)s->total.hits / (valid ? s->total.references : 1), valid, "null", a),
            number_or((double)s->total.faults / (valid ? s->total.references : 1), valid, "null", b),
            s->window, number_or(s->threshold, 1, "", c),
            number_or(s->mean_utilization, valid, "null", d),
            number_or(s->peak_utilization, valid, "null", e),
            s->warning_reference_steps, s->warning_on_transitions, s->final_occupied_frames);
    fprintf(f, "  \"settings\": {\n    \"trace_file\": \"%s\",\n    \"simulator_version\": \"%s\",\n"
               "    \"allocation\": \"global, lowest free frame\",\n"
               "    \"cleanup\": \"immediately after last reference; sample before cleanup\"",
            name, VMSIM_VERSION);

    /* Copy the workload settings JSON saved next to the trace (traces/x.csv -> traces/x.json). */
    snprintf(sidecar, sizeof sidecar, "%s", trace_path);
    len = strlen(sidecar);
    if (len > 4 && strcmp(sidecar + len - 4, ".csv") == 0) {
        strcpy(sidecar + len - 4, ".json");
        settings = read_text(sidecar);
        if (settings != NULL) {
            fprintf(f, ",\n    \"workload_metadata\": %s", settings);
            free(settings);
        }
    }
    fprintf(f, "\n  }\n}\n");
}

static void write_processes(FILE *f, const RunResult *r)
{
    int i;
    char a[32], b[32];
    fprintf(f, "pid,references,hits,faults,page_ins,eviction_writebacks,completion_flushes,"
               "hit_rate,fault_rate\n");
    for (i = 0; i < r->process_count; i++) {
        const Counters *c = &r->counts[i];
        fprintf(f, "%d,%ld,%ld,%ld,%ld,%ld,%ld,%s,%s\n", r->pids[i], c->references, c->hits,
                c->faults, c->page_ins, c->eviction_writebacks, c->completion_flushes,
                number_or((double)c->hits / c->references, 1, "", a),
                number_or((double)c->faults / c->references, 1, "", b));
    }
}

static void write_events(FILE *f, const RunResult *r)
{
    int i, k;
    char util[32];
    fprintf(f, "step,pid,page,op,result,frame,victim_pid,victim_page,victim_dirty,"
               "eviction_writebacks,occupied_frames,utilization,demand_pre,system_warning_pre,"
               "completed_pid,freed_frames,completion_flushes,demand_post,system_warning_post,"
               "occupied_frames_post\n");
    for (i = 0; i < r->event_count; i++) {
        const Event *e = &r->events[i];
        format_number((double)e->occupied / r->summary.frames, util, sizeof util);
        fprintf(f, "%d,%d,%d,%c,%s,%d,", e->step, e->pid, e->page, e->op,
                e->fault ? "FAULT" : "HIT", e->frame);
        if (e->victim_pid)
            fprintf(f, "%d,%d,%d,", e->victim_pid, e->victim_page, e->victim_dirty);
        else
            fprintf(f, "N/A,N/A,N/A,");
        fprintf(f, "%d,%d,%s,%d,%d,", e->eviction_writebacks, e->occupied, util,
                e->demand_pre, e->warning_pre);
        if (e->completed_pid) {
            fprintf(f, "%d,", e->completed_pid);
            for (k = 0; k < e->freed_count; k++)
                fprintf(f, k ? " %d" : "%d", e->freed[k]);
            fprintf(f, ",");
        } else {
            fprintf(f, "N/A,,");
        }
        fprintf(f, "%d,%d,%d,%d\n", e->completion_flushes, e->demand_post, e->warning_post,
                e->occupied_post);
    }
}

/* One row per running process per step: the data behind pressure.png. */
static void write_pressure(FILE *f, const RunResult *r)
{
    int i, p;
    char rate[32];
    fprintf(f, "step,pid,working_set,window_references,window_fault_rate,resident_frames,warning\n");
    for (i = 0; i < r->event_count; i++) {
        for (p = 0; p < r->process_count; p++) {
            const ProcessSnapshot *s = &r->events[i].procs[p];
            if (!s->active)
                continue;
            format_number(s->window_fault_rate, rate, sizeof rate);
            fprintf(f, "%d,%d,%d,%d,%s,%d,%d\n", r->events[i].step, r->pids[p], s->working_set,
                    s->window_references, rate, s->resident_frames, s->warning);
        }
    }
}

static void write_warnings(FILE *f, const RunResult *r)
{
    int i;
    fprintf(f, "step,stage,pid,warning,demand\n");
    for (i = 0; i < r->ws.transition_count; i++) {
        const Transition *t = &r->ws.transitions[i];
        fprintf(f, "%d,%s,%d,%s,%d\n", t->step, t->stage == STAGE_REFERENCE ? "reference" : "cleanup",
                t->pid, t->warning ? "True" : "False", t->demand);
    }
}

/* Example frame text: 2:P1/5*(r=1) means frame 2 holds PID 1 page 5, dirty, reference bit 1. */
static void print_frames(FILE *f, const Event *e, int frame_count)
{
    int i;
    for (i = 0; i < frame_count; i++) {
        const Frame *fr = &e->frames[i];
        if (i)
            fprintf(f, " | ");
        if (fr->used)
            fprintf(f, "%d:P%d/%d%s(r=%d)", i, fr->pid, fr->page, fr->dirty ? "*" : "", fr->referenced);
        else
            fprintf(f, "%d:empty", i);
    }
}

/* FIFO/LRU: frames from oldest stamp to newest (the next victim comes first). Clock: the hand. */
static void print_policy_state(FILE *f, const Event *e, Policy policy, int frame_count)
{
    int printed = 0, i;
    long last = -1;

    if (policy == CLOCK) {
        fprintf(f, "hand=%d", e->hand);
        return;
    }
    fprintf(f, "order=[");
    for (;;) {
        int next = -1;
        for (i = 0; i < frame_count; i++)
            if (e->frames[i].used && e->frames[i].stamp > last
                && (next < 0 || e->frames[i].stamp < e->frames[next].stamp))
                next = i;
        if (next < 0)
            break;
        fprintf(f, printed++ ? ", %d" : "%d", next);
        last = e->frames[next].stamp;
    }
    fprintf(f, "]");
}

void print_steps(FILE *f, const RunResult *r)
{
    int i, k;
    for (i = 0; i < r->event_count; i++) {
        const Event *e = &r->events[i];
        fprintf(f, "%4d P%d page=%d %c %-5s frame=%d", e->step, e->pid, e->page, e->op,
                e->fault ? "FAULT" : "HIT", e->frame);
        if (e->victim_pid)
            fprintf(f, " evict=P%d/%d", e->victim_pid, e->victim_page);
        fprintf(f, " [");
        print_frames(f, e, r->summary.frames);
        fprintf(f, "] D=%d warning=%s policy=", e->demand_pre, e->warning_pre ? "on" : "off");
        print_policy_state(f, e, r->summary.policy, r->summary.frames);
        fprintf(f, "\n");
        if (e->completed_pid) {
            fprintf(f, "     COMPLETE P%d: freed=[", e->completed_pid);
            for (k = 0; k < e->freed_count; k++)
                fprintf(f, k ? ", %d" : "%d", e->freed[k]);
            fprintf(f, "] flushes=%d D_after=%d\n", e->completion_flushes, e->demand_post);
        }
    }
}

int save_run(const RunResult *r, const char *dir, const char *trace_path)
{
    FILE *f;
    if (make_dirs(dir) != 0)
        return -1;

    if ((f = open_in(dir, "summary.json")) == NULL) return -1;
    write_summary_json(f, r, trace_path);
    fclose(f);

    if ((f = open_in(dir, "summary.csv")) == NULL) return -1;
    write_summary_header(f);
    write_summary_row(f, &r->summary);
    fclose(f);

    if ((f = open_in(dir, "processes.csv")) == NULL) return -1;
    write_processes(f, r);
    fclose(f);

    if ((f = open_in(dir, "events.csv")) == NULL) return -1;
    write_events(f, r);
    fclose(f);

    if ((f = open_in(dir, "pressure.csv")) == NULL) return -1;
    write_pressure(f, r);
    fclose(f);

    if ((f = open_in(dir, "warnings.csv")) == NULL) return -1;
    write_warnings(f, r);
    fclose(f);

    if ((f = open_in(dir, "trace.txt")) == NULL) return -1;
    fprintf(f, "Frames are sampled before completion cleanup. * = dirty, r = reference bit.\n");
    print_steps(f, r);
    fclose(f);
    return 0;
}

void print_summary(const RunResult *r)
{
    const Summary *s = &r->summary;
    char rate[32] = "N/A";
    char name[8];
    int i;

    if (s->total.references > 0)
        snprintf(rate, sizeof rate, "%.2f%%", 100.0 * s->total.faults / s->total.references);
    for (i = 0; policy_name(s->policy)[i]; i++)
        name[i] = (char)(policy_name(s->policy)[i] - 'a' + 'A');
    name[i] = '\0';
    printf("%-5s frames=%d references=%ld hits=%ld faults=%ld fault_rate=%s "
           "eviction_writes=%ld completion_flushes=%ld\n",
           name, s->frames, s->total.references, s->total.hits, s->total.faults, rate,
           s->total.eviction_writebacks, s->total.completion_flushes);
}
