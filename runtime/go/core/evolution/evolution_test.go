package evolution

import (
	"context"
	"testing"

	"agentman/runtime/go/core/capability"
	"agentman/runtime/go/core/experience"
)

type cap struct{ d capability.Definition }

func (c cap) Definition() capability.Definition         { return c.d }
func (c cap) Execute(context.Context, any) (any, error) { return nil, nil }

type factory struct{}

func (factory) FromParent(_ context.Context, p capability.Definition, g capability.Genome, _ []experience.Lesson, version string, generation uint64) (capability.Capability, error) {
	p.Generation = generation
	p.Version = version
	p.Genome = g
	return cap{d: p}, nil
}

func TestEvolveCreatesNewGeneration(t *testing.T) {
	base := cap{d: capability.Definition{ID: "x", Version: "1.0.0", Generation: 0, Genome: capability.Genome{{Name: "strategy", Value: "a", AllowedValues: []any{"a", "b"}, Mutable: true}}}}
	res, err := New(1).Evolve(context.Background(), []Candidate{{Capability: base, Fitness: 0.9}}, factory{}, nil)
	if err != nil {
		t.Fatal(err)
	}
	if res.Generation != 1 {
		t.Fatalf("generation=%d", res.Generation)
	}
}
