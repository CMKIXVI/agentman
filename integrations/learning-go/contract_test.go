package learning

import (
	"context"
	"errors"
	"strings"
	"testing"
)

func validContext() ExecutionContext {
	return ExecutionContext{TenantID: "tenant:acme", PrincipalID: "user-7", TraceID: "trace-9", IdempotencyKey: "idem-1"}
}

func TestValidateContextAcceptsServerOwnedIdentity(t *testing.T) {
	if err := ValidateContext(validContext()); err != nil { t.Fatalf("valid context rejected: %v", err) }
}

func TestValidateContextRejectsMissingFields(t *testing.T) {
	fields := []string{"tenant", "principal", "trace", "idempotency"}
	for _, field := range fields { t.Run(field, func(t *testing.T) {
		ctx := validContext()
		switch field { case "tenant": ctx.TenantID = ""; case "principal": ctx.PrincipalID = ""; case "trace": ctx.TraceID = ""; case "idempotency": ctx.IdempotencyKey = "" }
		if !errors.Is(ValidateContext(ctx), ErrInvalidContext) { t.Fatal("expected invalid-context error") }
	}) }
}

func TestValidateContextRejectsWhitespaceAndUnsafeCharacters(t *testing.T) {
	for _, value := range []string{" leading", "trailing ", "line\nbreak", "bad?value", "path/segment", strings.Repeat("a", MaxIdentityBytes+1)} {
		t.Run(value, func(t *testing.T) { ctx := validContext(); ctx.TraceID = value; if !errors.Is(ValidateContext(ctx), ErrInvalidContext) { t.Fatal("expected rejection") } })
	}
}

func TestValidateContextAllowsCanonicalLegacyCompanyIdentity(t *testing.T) {
	ctx := validContext(); ctx.TenantID = "company:acme-labs"
	if err := ValidateContext(ctx); err != nil { t.Fatalf("legacy-compatible tenant ID rejected: %v", err) }
}

func TestValidateExperienceInputAcceptsJSONPayload(t *testing.T) {
	input := ExperienceInput{RunID: "run-1", Outcome: "succeeded", Payload: map[string]any{"score": 0.9}}
	if err := ValidateExperienceInput(input); err != nil { t.Fatalf("valid experience rejected: %v", err) }
}

func TestValidateExperienceInputRejectsMissingRunAndOutcome(t *testing.T) {
	cases := []ExperienceInput{{Outcome: "ok", Payload: map[string]any{}}, {RunID: "run-1", Payload: map[string]any{}}}
	for i, input := range cases { if !errors.Is(ValidateExperienceInput(input), ErrInvalidInput) { t.Fatalf("case %d: expected invalid input", i) } }
}

func TestValidateExperienceInputRejectsNilPayload(t *testing.T) {
	if !errors.Is(ValidateExperienceInput(ExperienceInput{RunID: "run-1", Outcome: "ok"}), ErrInvalidInput) { t.Fatal("nil payload accepted") }
}

func TestValidateExperienceInputRejectsNonJSONPayload(t *testing.T) {
	input := ExperienceInput{RunID: "run-1", Outcome: "ok", Payload: map[string]any{"bad": make(chan int)}}
	if !errors.Is(ValidateExperienceInput(input), ErrInvalidInput) { t.Fatal("non-JSON payload accepted") }
}

func TestValidateExperienceInputEnforcesPayloadLimit(t *testing.T) {
	input := ExperienceInput{RunID: "run-1", Outcome: "ok", Payload: map[string]any{"body": strings.Repeat("x", MaxPayloadBytes)}}
	if !errors.Is(ValidateExperienceInput(input), ErrInvalidInput) { t.Fatal("oversized payload accepted") }
}

func TestValidateCandidateInputAcceptsDistinctEvidence(t *testing.T) {
	input := CandidateInput{CapabilityID: "search", BaseVersion: "1.2.0", ExperienceIDs: []string{"exp-1", "exp-2"}}
	if err := ValidateCandidateInput(input); err != nil { t.Fatalf("valid candidate rejected: %v", err) }
}

func TestValidateCandidateInputRequiresBoundedEvidence(t *testing.T) {
	for _, ids := range [][]string{nil, {}, makeIDs(101)} {
		if !errors.Is(ValidateCandidateInput(CandidateInput{CapabilityID: "search", BaseVersion: "1.0.0", ExperienceIDs: ids}), ErrInvalidInput) { t.Fatal("invalid evidence count accepted") }
	}
}

func TestValidateCandidateInputRejectsDuplicateEvidence(t *testing.T) {
	input := CandidateInput{CapabilityID: "search", BaseVersion: "1.0.0", ExperienceIDs: []string{"exp-1", "exp-1"}}
	if !errors.Is(ValidateCandidateInput(input), ErrInvalidInput) { t.Fatal("duplicate evidence accepted") }
}

func TestValidateCandidateInputRejectsUnsafeEvidenceID(t *testing.T) {
	input := CandidateInput{CapabilityID: "search", BaseVersion: "1.0.0", ExperienceIDs: []string{"../other"}}
	if !errors.Is(ValidateCandidateInput(input), ErrInvalidInput) { t.Fatal("unsafe evidence ID accepted") }
}

func TestValidateCandidateInputDoesNotGrantPromotion(t *testing.T) {
	input := CandidateInput{CapabilityID: "search", BaseVersion: "1.0.0", ExperienceIDs: []string{"exp-1"}}
	if err := ValidateCandidateInput(input); err != nil { t.Fatal(err) }
	// The contract intentionally exposes no Promote method on Adapter.
	var _ interface {
		RecordExperience(context.Context, ExecutionContext, ExperienceInput) (ExperienceReceipt, error)
		ProposeCandidate(context.Context, ExecutionContext, CandidateInput) (CandidateProposal, error)
	} = (*fakeAdapter)(nil)
}

type fakeAdapter struct{}
func (*fakeAdapter) RecordExperience(context.Context, ExecutionContext, ExperienceInput) (ExperienceReceipt, error) { return ExperienceReceipt{}, nil }
func (*fakeAdapter) ProposeCandidate(context.Context, ExecutionContext, CandidateInput) (CandidateProposal, error) { return CandidateProposal{}, nil }

func makeIDs(n int) []string { ids := make([]string, n); for i := range ids { ids[i] = "exp-" + strings.Repeat("a", i+1) }; return ids }
