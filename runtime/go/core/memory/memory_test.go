package memory

import (
	"agentman/runtime/go/core/experience"
	"context"
	"testing"
	"time"
)

func TestRememberRecall(t *testing.T) {
	s := New()
	if err := s.Remember(context.Background(), experience.Record{ID: "1", CapabilityID: "x", Timestamp: time.Now()}); err != nil {
		t.Fatal(err)
	}
	r, err := s.Recall(context.Background(), Query{CapabilityID: "x"})
	if err != nil || len(r) != 1 {
		t.Fatalf("records=%d err=%v", len(r), err)
	}
}
