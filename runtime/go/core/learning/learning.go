package learning

import (
	"context"
	"fmt"
	"time"

	"agentman/runtime/go/core/capability"
	"agentman/runtime/go/core/experience"
	"agentman/runtime/go/core/memory"
)

// LessonExtractor converts experience into durable knowledge. It is kept as an
// interface so domain-specific learning can be added without changing the
// evolutionary runtime.
type LessonExtractor interface {
	Extract(experience.Record) []experience.Lesson
}

type DefaultExtractor struct{}

func (DefaultExtractor) Extract(r experience.Record) []experience.Lesson {
	if r.Success {
		return []experience.Lesson{{Statement: fmt.Sprintf("Capability %s succeeded with fitness %.4f", r.CapabilityID, r.Fitness), Confidence: r.Fitness}}
	}
	return []experience.Lesson{{Statement: fmt.Sprintf("Capability %s failed and should be revised", r.CapabilityID), Confidence: 1 - r.Fitness}}
}

type Service struct {
	Memory    memory.Store
	Extractor LessonExtractor
}

func (s Service) Learn(ctx context.Context, r experience.Record) error {
	if r.Timestamp.IsZero() {
		r.Timestamp = time.Now().UTC()
	}
	if s.Extractor == nil {
		s.Extractor = DefaultExtractor{}
	}
	r.Lessons = append(r.Lessons, s.Extractor.Extract(r)...)
	if s.Memory == nil {
		return fmt.Errorf("learning memory store is required")
	}
	return s.Memory.Remember(ctx, r)
}

// ApplyLessons is intentionally explicit: lessons become part of a new
// capability only through the evolutionary factory. This prevents arbitrary
// memory text from silently mutating executable behavior.
type Factory interface {
	FromParent(capability.Definition, capability.Genome, []experience.Lesson, string, uint64) (capability.Capability, error)
}
