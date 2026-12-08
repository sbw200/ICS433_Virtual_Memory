/* Reading and writing trace CSV files. The whole file is checked before anything runs. */
#include <stdlib.h>
#include <string.h>
#include "vmsim.h"

void trace_init(Trace *t)
{
    t->refs = NULL;
    t->count = 0;
    t->capacity = 0;
}

void trace_add(Trace *t, int pid, int page, char op)
{
    if (t->count == t->capacity) {
        Ref *bigger;
        t->capacity = t->capacity ? t->capacity * 2 : 64;
        bigger = xmalloc(sizeof(Ref) * (size_t)t->capacity);
        if (t->count)
            memcpy(bigger, t->refs, sizeof(Ref) * (size_t)t->count);
        free(t->refs);
        t->refs = bigger;
    }
    t->refs[t->count].pid = pid;
    t->refs[t->count].page = page;
    t->refs[t->count].op = op;
    t->count++;
}

void trace_free(Trace *t)
{
    free(t->refs);
    trace_init(t);
}

/* Reads a whole number made only of digits 0-9. Returns -1 if the text is not one. */
static long parse_digits(const char *text)
{
    long value = 0;
    if (*text == '\0')
        return -1;
    for (; *text; text++) {
        if (*text < '0' || *text > '9')
            return -1;
        value = value * 10 + (*text - '0');
        if (value > 2147483647L)
            return -2;
    }
    return value;
}

static void strip_newline(char *line)
{
    size_t n = strlen(line);
    while (n > 0 && (line[n - 1] == '\n' || line[n - 1] == '\r'))
        line[--n] = '\0';
}

int read_trace(const char *path, Trace *t)
{
    char line[512];
    int row = 1;
    FILE *f = fopen(path, "rb");

    trace_init(t);
    if (f == NULL)
        return fail("cannot open trace file '%s'", path);

    if (fgets(line, sizeof line, f) == NULL || (strip_newline(line), strcmp(line, "pid,page,op") != 0)) {
        fclose(f);
        return fail("CSV header must be exactly pid,page,op");
    }

    while (fgets(line, sizeof line, f) != NULL) {
        char *fields[3];
        int count = 0;
        char *p = line;
        long pid, page;

        row++;
        if (strchr(line, '\n') == NULL && !feof(f)) {
            fclose(f);
            trace_free(t);
            return fail("CSV row %d: line is too long", row);
        }
        strip_newline(line);

        /* Split the line at commas. */
        fields[count++] = p;
        while ((p = strchr(p, ',')) != NULL) {
            *p++ = '\0';
            if (count == 3) { count = 4; break; }
            fields[count++] = p;
        }

        if (line[0] == '\0' || count != 3) {
            fclose(f);
            trace_free(t);
            return fail("CSV row %d: expected 3 fields; blank rows are invalid", row);
        }
        pid = parse_digits(fields[0]);
        page = parse_digits(fields[1]);
        if (pid == -1 || page == -1) {
            fclose(f);
            trace_free(t);
            return fail("CSV row %d: PID/page must contain decimal digits only", row);
        }
        if (pid == -2 || page == -2) {
            fclose(f);
            trace_free(t);
            return fail("CSV row %d: PID/page is too large", row);
        }
        if (pid == 0) {
            fclose(f);
            trace_free(t);
            return fail("CSV row %d: PID must be a positive integer", row);
        }
        if (strcmp(fields[2], "R") != 0 && strcmp(fields[2], "W") != 0) {
            fclose(f);
            trace_free(t);
            return fail("CSV row %d: operation must be uppercase R or W", row);
        }
        trace_add(t, (int)pid, (int)page, fields[2][0]);
    }
    fclose(f);
    return 0;
}

int write_trace(const char *path, const Trace *t)
{
    int i;
    FILE *f = fopen(path, "wb");
    if (f == NULL)
        return fail("cannot write '%s'", path);
    fprintf(f, "pid,page,op\n");
    for (i = 0; i < t->count; i++)
        fprintf(f, "%d,%d,%c\n", t->refs[i].pid, t->refs[i].page, t->refs[i].op);
    fclose(f);
    return 0;
}
