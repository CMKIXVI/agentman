package capability

import "context"

type Type string

const (
	TypeAtomic    Type = "atomic"
	TypeComposite Type = "composite"
)

// Definition describes a versioned, executable capability. The Genome is the
// mutable part of a capability: it contains the strategy/parameters that can
// be evolved from experience without requiring the model or runtime itself to
// be replaced.
type Definition struct {
	ID           string       `json:"id"`
	Name         string       `json:"name"`
	Version      string       `json:"version"`
	Generation   uint64       `json:"generation"`
	Type         Type         `json:"type"`
	Lineage      Lineage      `json:"lineage"`
	Intent       Intent       `json:"intent"`
	Input        Input        `json:"input"`
	Behavior     Behavior     `json:"behavior"`
	Genome       Genome       `json:"genome"`
	Output       Output       `json:"output"`
	Verification Verification `json:"verification"`
}

type Lineage struct {
	ParentVersion     string   `json:"parent_version,omitempty"`
	Ancestors         []string `json:"ancestors,omitempty"`
	SourceExperiences []string `json:"source_experiences,omitempty"`
}

type Intent struct {
	Purpose        string `json:"purpose"`
	DesiredOutcome string `json:"desired_outcome"`
}

type Input struct {
	Parameters map[string]any `json:"parameters"`
	Context    map[string]any `json:"context"`
}

type Behavior struct {
	Semantics string `json:"semantics"`
}

// Gene is an evolvable part of a capability. AllowedValues, when supplied,
// define the search space used by mutation/crossover.
type Gene struct {
	Name          string `json:"name"`
	Value         any    `json:"value"`
	AllowedValues []any  `json:"allowed_values,omitempty"`
	Mutable       bool   `json:"mutable"`
}

type Genome []Gene

type Output struct {
	Result       any            `json:"result"`
	StateChanges map[string]any `json:"state_changes"`
}

type Verification struct {
	SuccessCriteria []string `json:"success_criteria"`
	Method          string   `json:"verification_method"`
}

type Capability interface {
	Definition() Definition
	Execute(context.Context, any) (any, error)
}
