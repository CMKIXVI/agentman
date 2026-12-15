package registry

import (
	"context"
	"testing"

	"agentman/runtime/go/core/capability"
)

type testCapability struct{ definition capability.Definition }

func (c testCapability) Definition() capability.Definition         { return c.definition }
func (c testCapability) Execute(context.Context, any) (any, error) { return nil, nil }

func TestRegisterResolveAndListVersions(t *testing.T) {
	r := New()
	if err := r.Register(testCapability{definition: capability.Definition{ID: "lead-score", Version: "1.0.0"}}); err != nil {
		t.Fatal(err)
	}
	got, err := r.Resolve(context.Background(), "lead-score", "1.0.0")
	if err != nil || got.Definition().ID != "lead-score" {
		t.Fatalf("resolve failed: capability=%v err=%v", got, err)
	}
	versions, err := r.Versions(context.Background(), "lead-score")
	if err != nil || len(versions) != 1 || versions[0] != "1.0.0" {
		t.Fatalf("versions=%v err=%v", versions, err)
	}
}
