CPP ?= cc -E
CPPFLAGS += -P -x c -w -I../utils

SED ?= sed
CHMOD ?= chmod
RM ?= rm -f

TARGET := install.sh
SOURCE := install.ish
DEPS := $(wildcard ../utils/*)

.PHONY: all install clean

all: $(TARGET)

$(TARGET): $(SOURCE) $(DEPS)
	$(CPP) $(CPPFLAGS) $(SOURCE) -o $(TARGET)
	$(SED) -i '1i #!/bin/env bash' $(TARGET)
	$(CHMOD) +x $(TARGET)

install: $(TARGET)
	./$(TARGET)

clean:
	$(RM) $(TARGET)
