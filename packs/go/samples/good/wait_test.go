package sample

import (
	"testing"
	"time"
)

func TestWaits(t *testing.T) {
	done := make(chan struct{})
	close(done)
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("never closed")
	}
}
