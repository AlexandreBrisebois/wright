package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/printer"
	"go/token"
	"os"
	"strings"
)

type mutant struct {
	Kind  string `json:"kind"`
	Line  int    `json:"line"`
	Last  int    `json:"last"`
	Desc  string `json:"desc"`
	Start int    `json:"start"`
	End   int    `json:"end"`
	Repl  string `json:"repl"`
	Body  bool   `json:"body"`
}

var flips = map[token.Token]token.Token{
	token.EQL: token.NEQ, token.NEQ: token.EQL,
	token.LSS: token.GEQ, token.GEQ: token.LSS,
	token.GTR: token.LEQ, token.LEQ: token.GTR,
	token.LAND: token.LOR, token.LOR: token.LAND,
	token.ADD: token.SUB, token.SUB: token.ADD,
	token.MUL: token.QUO, token.QUO: token.MUL,
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: gomutants FILE.go")
		os.Exit(2)
	}
	set := token.NewFileSet()
	file, err := parser.ParseFile(set, os.Args[1], nil, parser.SkipObjectResolution)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	found := []mutant{}
	var bodies []*ast.BlockStmt
	line := func(p token.Pos) int { return set.Position(p).Line }
	offset := func(p token.Pos) int { return set.Position(p).Offset }
	swap := func(at token.Pos, old, repl string) {
		found = append(found, mutant{Kind: "flip", Line: line(at), Last: line(at), Desc: old + " -> " + repl, Start: offset(at), End: offset(at) + len(old), Repl: repl})
	}
	ast.Inspect(file, func(node ast.Node) bool {
		switch n := node.(type) {
		case *ast.BinaryExpr:
			if other, ok := flips[n.Op]; ok {
				swap(n.OpPos, n.Op.String(), other.String())
			}
		case *ast.UnaryExpr:
			if n.Op == token.NOT {
				found = append(found, mutant{Kind: "flip", Line: line(n.OpPos), Last: line(n.OpPos), Desc: "drop !", Start: offset(n.OpPos), End: offset(n.OpPos) + 1})
			}
		case *ast.Ident:
			if n.Name == "true" {
				swap(n.Pos(), "true", "false")
			} else if n.Name == "false" {
				swap(n.Pos(), "false", "true")
			}
		case *ast.FuncLit:
			bodies = append(bodies, n.Body)
		case *ast.FuncDecl:
			if n.Body != nil {
				bodies = append(bodies, n.Body)
			}
			if n.Body != nil && len(n.Body.List) > 0 {
				at := offset(n.Body.Lbrace) + 1
				found = append(found, mutant{Kind: "hollow", Line: line(n.Pos()), Last: line(n.End()), Desc: n.Name.Name + "() returns zero values", Start: at, End: at, Repl: earlyReturn(set, n.Type.Results)})
			}
		}
		return true
	})
	for i := range found {
		for _, body := range bodies {
			if found[i].Start > offset(body.Lbrace) && found[i].Start <= offset(body.Rbrace) {
				found[i].Body = true
			}
		}
	}
	if err := json.NewEncoder(os.Stdout).Encode(found); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func earlyReturn(set *token.FileSet, results *ast.FieldList) string {
	var declarations, names []string
	if results != nil {
		for _, field := range results.List {
			var kind bytes.Buffer
			if err := printer.Fprint(&kind, set, field.Type); err != nil {
				return "\nif true { panic(\"mutant\") }\n"
			}
			count := len(field.Names)
			if count == 0 {
				count = 1
			}
			for i := 0; i < count; i++ {
				name := fmt.Sprintf("mutantZero%d", len(names))
				names = append(names, name)
				declarations = append(declarations, "var "+name+" "+kind.String())
			}
		}
	}
	return "\n" + strings.Join(declarations, "\n") + "\nif true { return " + strings.Join(names, ", ") + " }\n"
}
