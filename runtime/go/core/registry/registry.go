package registry

import (
	"context"
	"fmt"
	"sort"
	"sync"

	"agentman/runtime/go/core/capability"
)

type Registry interface {
	Register(capability.Capability) error
	Resolve(context.Context, string, string) (capability.Capability, error)
	ResolveLatest(context.Context, string) (capability.Capability, error)
	Versions(context.Context, string) ([]string, error)
}

type InMemory struct {
	mu    sync.RWMutex
	items map[string]capability.Capability
}

func New() *InMemory { return &InMemory{items: map[string]capability.Capability{}} }

func (r *InMemory) Register(c capability.Capability) error {
	if c == nil {
		return fmt.Errorf("capability is nil")
	}
	d := c.Definition()
	if d.ID == "" {
		return fmt.Errorf("capability id is required")
	}
	if d.Version == "" {
		return fmt.Errorf("capability version is required")
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	r.items[key(d.ID, d.Version)] = c
	return nil
}

func (r *InMemory) Resolve(_ context.Context, id, version string) (capability.Capability, error) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	c, ok := r.items[key(id, version)]
	if !ok {
		return nil, fmt.Errorf("capability %s@%s not found", id, version)
	}
	return c, nil
}

func (r *InMemory) ResolveLatest(ctx context.Context, id string) (capability.Capability, error) {
	vs, err := r.Versions(ctx, id)
	if err != nil {
		return nil, err
	}
	if len(vs) == 0 {
		return nil, fmt.Errorf("capability %s not found", id)
	}
	return r.Resolve(ctx, id, vs[len(vs)-1])
}

func (r *InMemory) Versions(_ context.Context, id string) ([]string, error) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	vs := make([]string, 0)
	for k := range r.items {
		if len(k) > len(id)+1 && k[:len(id)+1] == id+"@" {
			vs = append(vs, k[len(id)+1:])
		}
	}
	sort.Strings(vs)
	return vs, nil
}

func key(id, version string) string { return id + "@" + version }
