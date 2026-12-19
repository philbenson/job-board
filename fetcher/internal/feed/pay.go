package feed

import (
	"encoding/json"
	"strconv"
	"strings"
)

// PayRange is a range of pay in words, "EUR 62000 to 74500.5 per year", the
// numbers as the feed writes them. One bound alone says which it is. With no
// bound there is nothing to say, and it is "".
//
// The bounds are raw, so that one written another way costs the bound and not
// the whole board.
func PayRange(lowest, highest json.RawMessage, currency, period string) string {
	low, high := amountOf(lowest), amountOf(highest)
	var before, amount string
	switch {
	case low == "" && high == "":
		return ""
	case low == "":
		before, amount = "up to", high
	case high == "":
		before, amount = "from", low
	case low == high:
		amount = low
	default:
		amount = low + " to " + high
	}
	words := strings.Fields(strings.Join([]string{before, currency, amount, period}, " "))
	return strings.Join(words, " ") // no double space where a part is empty
}

// amountOf is a bound as the feed writes it, or nothing unless it is a number
// above zero: nobody offers zero, so it stands for a bound left out.
func amountOf(bound json.RawMessage) string {
	amount, err := strconv.ParseFloat(string(bound), 64)
	if err != nil || amount <= 0 {
		return ""
	}
	return string(bound)
}
