CROSS_COMPILE ?=
CC := $(CROSS_COMPILE)gcc
CFLAGS ?= -O2 -Wall -Wextra -fPIC -std=c11 -Iinclude
LDFLAGS ?= -shared -lm

TARGET := hid_thing.so
SRCS := salamander_hid.c ipc_client.c

.PHONY: all clean test

all: $(TARGET)

$(TARGET): $(SRCS) ipc_client.h include/llizard_plugin.h include/llz_sdk_input.h include/raylib_abi.h
	$(CC) $(CFLAGS) $(SRCS) -o $@ $(LDFLAGS)

test: test_ipc_client.c ipc_client.c ipc_client.h
	$(CC) -O2 -Wall -Wextra -std=c11 -Iinclude test_ipc_client.c ipc_client.c -o test_ipc_client -lm
	./test_ipc_client
	rm -f test_ipc_client

clean:
	rm -f $(TARGET) test_ipc_client
