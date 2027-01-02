// Package learning defines the AgentMan-owned boundary for optional learning
// adapters. It intentionally contains no YNDRA-specific types or dependencies.
package learning

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"
)

const (
	MaxIdentityBytes = 256
	MaxPayloadBytes  = 64 << 10
)

var (
	ErrInvalidContext = errors.New("learning: invalid execution context")
	ErrInvalidInput   = errors.New("learning: invalid input")
	ErrUnavailable    = errors.New("learning: adapter unavailable")
)

var identityPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._:@-]*$`)

// ExecutionContext is constructed by the AgentMan server, never from model or
// browser input. IdempotencyKey is required for retryable write operations.
type ExecutionContext struct {
	TenantID       string
	PrincipalID    string
	TraceID        string
	IdempotencyKey string
}

// ExperienceInput is an immutable observation of a completed AgentMan run.
type ExperienceInput struct {
	RunID   string         `json:"run_id"`
	Outcome string         `json:"outcome"`
	Payload map[string]any `json:"payload"`
}

type ExperienceReceipt struct {
	ExperienceID string `json:"experience_id"`
	Recorded     bool   `json:"recorded"`
}

// CandidateInput requests a proposal only; it cannot publish or activate a
// capability version.
type CandidateInput struct {
	CapabilityID  string   `json:"capability_id"`
	BaseVersion   string   `json:"base_version"`
	ExperienceIDs []string `json:"experience_ids"`
}

type CandidateProposal struct {
	ProposalID   string `json:"proposal_id"`
	CapabilityID string `json:"capability_id"`
	BaseVersion  string `json:"base_version"`
	Status       string `json:"status"`
}

// Adapter implementations must propagate context cancellation and deadlines.
// Implementations must treat both methods as idempotent for the supplied key.
// Promotion is deliberately absent and remains an AgentMan-authorized action.
type Adapter interface {
	RecordExperience(ctx context.Context, identity ExecutionContext, input ExperienceInput) (ExperienceReceipt, error)
	ProposeCandidate(ctx context.Context, identity ExecutionContext, input CandidateInput) (CandidateProposal, error)
}

func ValidateContext(ctx ExecutionContext) error {
	for name, value := range map[string]string{
		"tenant": ctx.TenantID, "principal": ctx.PrincipalID,
		"trace": ctx.TraceID, "idempotency": ctx.IdempotencyKey,
	} {
		if !validIdentity(value) {
			return fmt.Errorf("%w: %s", ErrInvalidContext, name)
		}
	}
	return nil
}

func ValidateExperienceInput(input ExperienceInput) error {
	if !validIdentity(input.RunID) || strings.TrimSpace(input.Outcome) == "" || len(input.Outcome) > 64 {
		return fmt.Errorf("%w: run_id and bounded outcome are required", ErrInvalidInput)
	}
	return validatePayload(input.Payload)
}

func ValidateCandidateInput(input CandidateInput) error {
	if !validIdentity(input.CapabilityID) || !validIdentity(input.BaseVersion) {
		return fmt.Errorf("%w: capability and base version are required", ErrInvalidInput)
	}
	if len(input.ExperienceIDs) == 0 || len(input.ExperienceIDs) > 100 {
		return fmt.Errorf("%w: experience_ids must contain 1..100 entries", ErrInvalidInput)
	}
	seen := make(map[string]struct{}, len(input.ExperienceIDs))
	for _, id := range input.ExperienceIDs {
		if !validIdentity(id) {
			return fmt.Errorf("%w: invalid experience identifier", ErrInvalidInput)
		}
		if _, exists := seen[id]; exists {
			return fmt.Errorf("%w: duplicate experience identifier", ErrInvalidInput)
		}
		seen[id] = struct{}{}
	}
	return nil
}

func validatePayload(payload map[string]any) error {
	if payload == nil {
		return fmt.Errorf("%w: payload must be an object", ErrInvalidInput)
	}
	encoded, err := json.Marshal(payload)
	if err != nil {
		return fmt.Errorf("%w: payload is not JSON-compatible: %v", ErrInvalidInput, err)
	}
	if len(encoded) > MaxPayloadBytes {
		return fmt.Errorf("%w: payload exceeds %d bytes", ErrInvalidInput, MaxPayloadBytes)
	}
	return nil
}

func validIdentity(value string) bool {
	return len(value) > 0 && len(value) <= MaxIdentityBytes &&
		strings.TrimSpace(value) == value && identityPattern.MatchString(value)
}
