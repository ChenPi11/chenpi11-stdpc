CPP ?= cc -E
CPPFLAGS += -P -x c -w -Iutils

SED ?= sed
CHMOD ?= chmod
RM ?= rm -f

ISH_SRCS := $(wildcard *.ish) $(wildcard */*.ish)
SH_TARGETS := $(ISH_SRCS:.ish=.sh)
UTILS_DEPS := $(wildcard utils/*)
SUBDIRS := $(sort $(patsubst %/Makefile,%,$(wildcard */Makefile)))

.PHONY: all install clean

all: $(SH_TARGETS)

%.sh: %.ish $(UTILS_DEPS)
	$(CPP) $(CPPFLAGS) $< -o $@
	$(SED) -i '1i #!/bin/env bash' $@
	$(CHMOD) +x $@

install: all
	./install.sh

clean:
	$(RM) $(SH_TARGETS)
	@for dir in $(SUBDIRS); do \
		$(MAKE) --no-print-directory -C $$dir clean || exit 1; \
	done
