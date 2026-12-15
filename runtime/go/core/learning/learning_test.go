package learning

import (
	"agentman/runtime/go/core/experience"
	"agentman/runtime/go/core/memory"
	"context"
	"testing"
)

func TestLearnStoresLesson(t *testing.T) {
	s := Service{Memory: memory.New()}
	r := experience.Record{ID: "1", CapabilityID: "x", Success: true, Fitness: 0.9}
	if err := s.Learn(context.Background(), r); err != nil {
		t.Fatal(err)
	}
	got, _ := s.Memory.Recall(context.Background(), memory.Query{CapabilityID: "x"})
	if len(got) != 1 || len(got[0].Lessons) == 0 {
		t.Fatal("lesson was not stored")
	}
}
