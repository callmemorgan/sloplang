package main

import (
	"fmt"
	"io"
	"os"
)

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	sheet, err := parse(src)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	entries, err := evaluate(sheet)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	showEntries(entries)
}
