CC ?= gcc
CFLAGS ?= -static -O2 -w

appdoor: appdoor.c
	$(CC) $(CFLAGS) -o appdoor appdoor.c

test: appdoor
	bash test_host.sh

clean:
	rm -f appdoor

.PHONY: test clean
