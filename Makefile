CC ?= clang
CFLAGS ?= -O2 -Wall -Wextra -fPIC
LDFLAGS = -shared -framework IOKit -framework CoreFoundation

TARGET = native/libadfu_iokit.dylib
SRC = native/adfu_iokit.c

.PHONY: all clean

all: $(TARGET)

$(TARGET): $(SRC)
	$(CC) $(CFLAGS) $(SRC) $(LDFLAGS) -o $(TARGET)

clean:
	rm -f $(TARGET)
