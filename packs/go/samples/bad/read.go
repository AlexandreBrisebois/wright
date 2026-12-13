package bad

import "os"

func Read(path string) []byte {
	data, _ := os.ReadFile(path)
	return data
}
