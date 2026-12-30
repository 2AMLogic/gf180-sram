#!/usr/bin/env bash
# Join the first words of the dispatch stage banners in a captured log.
keys_line() {
    awk '/^=== / {
        sub(/^=== /, "")
        sub(/ ===$/, "")
        printf "%s%s", separator, $1
        separator = " "
    }
    END { print "" }' < "$1"
}
