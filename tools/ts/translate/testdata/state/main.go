// Command state counts the words in the .txt files of a folder. It can save its
// heap and go on from there when only the text of those files has changed.
package main

import (
	"os"
	"sort"
	"strconv"

	"slop"
)

type page struct {
	name  string
	words map[string]int
	total int
}

type book struct {
	folder string
	pages  []*page
	runs   int
}

var saved *book

// listing is the text that ReadDir starts from.
//
//slop:list_dir(path)
func listing(path string) string

func read(name string) *page {
	data, err := os.ReadFile(name)
	if err != nil {
		slop.Ask('F', name, "")
		return &page{name: name}
	}
	text := string(data)
	slop.Ask('s', name, slop.Hash(text))
	p := &page{name: name, words: map[string]int{}}
	word := ""
	for i := 0; i <= len(text); i++ {
		if i == len(text) || text[i] == ' ' || text[i] == '\n' {
			if word != "" {
				p.words[word]++
				p.total++
			}
			word = ""
		} else {
			word += string(text[i])
		}
	}
	return p
}

func (b *book) print() {
	out := ""
	total := 0
	all := map[string]int{}
	for _, p := range b.pages {
		out += p.name + " " + strconv.Itoa(p.total) + " " + strconv.Itoa(len(p.words)) + "\n"
		total += p.total
		for w, n := range p.words {
			all[w] += n
		}
	}
	var words []string
	for w := range all {
		words = append(words, w)
	}
	sort.Strings(words)
	for _, w := range words {
		out += w + "=" + strconv.Itoa(all[w]) + " "
	}
	slop.Out = append(slop.Out, out+strconv.Itoa(total)+"\n"...)
}

func main() {
	folder := os.Args[1]
	slop.Asking = slop.Wanted()
	b := &book{folder: folder}
	slop.Ask('g', folder, listing(folder))
	if s, err := os.Stat(folder + "/settings"); err == nil && !s.IsDir() {
		text, _ := os.ReadFile(folder + "/settings")
		slop.Ask('c', folder+"/settings", slop.Hash(string(text)))
		b.runs = len(text)
	} else {
		slop.Ask('F', folder+"/settings", "")
	}
	for _, name := range pages(folder) {
		b.pages = append(b.pages, read(name))
	}
	b.print()
	saved = b
	code := len(b.pages) % 7
	if slop.Asking {
		slop.Save(slop.Asked, false, code)
	}
	os.Stdout.Write(slop.Out)
	os.Exit(code)
}

func pages(folder string) (out []string) {
	entries, _ := os.ReadDir(folder)
	for _, e := range entries {
		if n := e.Name(); len(n) > 4 && n[len(n)-4:] == ".txt" {
			out = append(out, folder+"/"+n)
		}
	}
	return
}

func resumed() {
	slop.Out, slop.Asked = nil, nil
	b := saved
	for text := slop.Changes(); text != ""; {
		end := 0
		for text[end] != 0 {
			end++
		}
		name := text[1:end]
		if text[0] == 'g' {
			now := pages(b.folder)
			if len(now) != len(b.pages) {
				slop.Restart()
			}
			for i, n := range now {
				if n != b.pages[i].name {
					slop.Restart()
				}
			}
			slop.Ask('g', b.folder, listing(b.folder))
		}
		for i, p := range b.pages {
			if p.name == name {
				b.pages[i] = read(name)
			}
		}
		text = text[end+1:]
	}
	b.runs++
	b.print()
	code := len(b.pages) % 7
	slop.Save(slop.Asked, true, code)
	os.Exit(code)
}
