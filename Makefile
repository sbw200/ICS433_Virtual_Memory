# Build the simulator and its tests with gcc (Linux, WSL, macOS, or MSYS2 on Windows).
#   make          build ./vmsim
#   make test     build and run the 60 tests
#   make demo     rebuild every trace, result and chart (needs Python + matplotlib for charts)
#   make clean    remove built files

CC ?= gcc
CFLAGS = -std=c11 -O2 -Wall -Wextra -pedantic
SRC = src/util.c src/rng.c src/trace.c src/workload.c src/policy.c src/analysis.c \
      src/engine.c src/output.c src/cli.c

all: vmsim

vmsim: $(SRC) src/main.c src/vmsim.h
	$(CC) $(CFLAGS) -o vmsim $(SRC) src/main.c -lm

test_vmsim: $(SRC) tests/test_vmsim.c src/vmsim.h
	$(CC) $(CFLAGS) -o test_vmsim tests/test_vmsim.c $(SRC) -lm

test: test_vmsim
	./test_vmsim

demo: vmsim
	sh run_demo.sh

clean:
	rm -rf vmsim vmsim.exe test_vmsim test_vmsim.exe tests/tmp

.PHONY: all test demo clean
