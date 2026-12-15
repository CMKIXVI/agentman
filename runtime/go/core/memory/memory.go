package memory

import (
	"context"
	"sort"
	"strings"
	"sync"

	"agentman/runtime/go/core/experience"
)

// Store is deliberately simple and transport/database agnostic. A persistent
// implementation can replace it without changing the learning model.
type Store interface {
	Remember(context.Context, experience.Record) error
	Recall(context.Context, Query) ([]experience.Record, error)
}

type Query struct {
	CapabilityID string
	Tags         []string
	Limit        int
}

type InMemory struct {
	mu      sync.RWMutex
	records []experience.Record
}

func New() *InMemory { return &InMemory{} }

func (s *InMemory) Remember(_ context.Context, r experience.Record) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.records = append(s.records, r)
	return nil
}

func (s *InMemory) Recall(_ context.Context, q Query) ([]experience.Record, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	matches := make([]experience.Record, 0)
	for _, r := range s.records {
		if q.CapabilityID != "" && r.CapabilityID != q.CapabilityID {
			continue
		}
		if len(q.Tags) > 0 && !hasTags(r, q.Tags) {
			continue
		}
		matches = append(matches, r)
	}
	sort.Slice(matches, func(i, j int) bool { return matches[i].Timestamp.After(matches[j].Timestamp) })
	if q.Limit > 0 && len(matches) > q.Limit {
		matches = matches[:q.Limit]
	}
	return matches, nil
}

func hasTags(r experience.Record, wanted []string) bool {
	for _, w := range wanted {
		found := false
		for _, l := range r.Lessons {
			for _, tag := range l.Tags {
				if strings.EqualFold(tag, w) {
					found = true
					break
				}
			}
			if found {
				break
			}
		}
		if !found {
			return false
		}
	}
	return true
}
