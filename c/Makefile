default: all

CC=gcc

# -std=gnu99 lets us define vars anywhere. We use it instead of -std=c99 to make
# -the be64toh() function available.
CFLAGS=-Wall -Wextra -Wswitch-default -Wswitch-enum -Wformat-y2k -Wformat-security -Wshadow -Werror -pedantic-errors -g -std=gnu99 -I/usr/local/include

all: ruc

ruc: ruc.o
	$(CC) $(CFLAGS) -o $@ $^ $(LIB) $(INC)

ruc.o: ruc.c

test: ruc
	python ruc_test.py

install:
	@echo "Doesn't yet install"

tidy:
	rm -f *.o *~ *.so 

clean: tidy
	rm -f udpc
