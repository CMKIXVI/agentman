package workflow

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"strconv"
	"strings"
	"time"
)

type Action func(context.Context, map[string]any) (map[string]any, error)

type Engine struct {
	store   Store
	actions map[string]Action
	now     func() time.Time
}

func NewEngine(store Store) *Engine {
	return &Engine{store: store, actions: map[string]Action{}, now: time.Now}
}

func (e *Engine) Register(name string, action Action) error {
	if strings.TrimSpace(name) == "" || action == nil {
		return fmt.Errorf("action name and implementation are required")
	}
	if _, ok := e.actions[name]; ok {
		return fmt.Errorf("action %q already registered", name)
	}
	e.actions[name] = action
	return nil
}

// Run executes a validated workflow in declaration order. A step can consume
// earlier step outputs with an input value of the form
// {"$from":{"step":"step-id","path":"result.nested.value"}}.
// The source step must also appear in DependsOn; dependencies are therefore
// both an execution-order contract and an explicit data-access boundary.
func (e *Engine) Run(ctx context.Context, tenant, company string, d Definition) (Run, error) {
	if strings.TrimSpace(tenant) == "" || strings.TrimSpace(company) == "" {
		return Run{}, fmt.Errorf("%w: tenant and company are required", ErrInvalid)
	}
	if err := d.Validate(); err != nil {
		return Run{}, err
	}
	for _, s := range d.Steps {
		if _, ok := e.actions[s.Action]; !ok {
			return Run{}, fmt.Errorf("%w: %s", ErrActionUnavailable, s.Action)
		}
	}

	idBytes := make([]byte, 16)
	if _, err := rand.Read(idBytes); err != nil {
		return Run{}, err
	}
	now := e.now().UTC()
	run := Run{
		ID: hex.EncodeToString(idBytes), TenantID: tenant, CompanyID: company,
		Name: strings.TrimSpace(d.Name), Status: "running", CreatedAt: now,
		UpdatedAt: now, Steps: make([]StepResult, len(d.Steps)),
	}
	for i, s := range d.Steps {
		run.Steps[i] = StepResult{StepID: s.ID, Status: "queued"}
	}
	var err error
	run, err = e.store.Create(run)
	if err != nil {
		return Run{}, err
	}

	outputs := make(map[string]map[string]any, len(d.Steps))
	for i, s := range d.Steps {
		start := e.now().UTC()
		run.Steps[i].Status = "running"
		run.Steps[i].StartedAt = start
		run.UpdatedAt = start
		if err = e.store.Update(run); err != nil {
			return run, err
		}

		input, actionErr := resolveInput(s.Input, outputs, s.DependsOn)
		var output map[string]any
		if actionErr == nil {
			output, actionErr = e.actions[s.Action](ctx, input)
		}
		finish := e.now().UTC()
		run.Steps[i].FinishedAt = finish
		if actionErr != nil {
			run.Steps[i].Status = "failed"
			run.Steps[i].Error = actionErr.Error()
			for j := i + 1; j < len(run.Steps); j++ {
				run.Steps[j].Status = "skipped"
				run.Steps[j].FinishedAt = finish
			}
			run.Status = "failed"
			run.UpdatedAt = finish
			if persistErr := e.store.Update(run); persistErr != nil {
				return run, fmt.Errorf("step %s failed (%v); persist failure state: %w", s.ID, actionErr, persistErr)
			}
			return run, fmt.Errorf("step %s failed: %w", s.ID, actionErr)
		}
		run.Steps[i].Status = "succeeded"
		run.Steps[i].Output = output
		outputs[s.ID] = output
		run.UpdatedAt = finish
		if err = e.store.Update(run); err != nil {
			return run, err
		}
	}
	run.Status = "succeeded"
	run.UpdatedAt = e.now().UTC()
	if err = e.store.Update(run); err != nil {
		return run, err
	}
	return run, nil
}

func resolveInput(input map[string]any, outputs map[string]map[string]any, dependencies []string) (map[string]any, error) {
	resolved, err := resolveValue(input, outputs, dependencies)
	if err != nil {
		return nil, err
	}
	result, ok := resolved.(map[string]any)
	if !ok {
		return nil, fmt.Errorf("%w: step input must be an object", ErrInvalid)
	}
	return result, nil
}

func resolveValue(value any, outputs map[string]map[string]any, dependencies []string) (any, error) {
	switch v := value.(type) {
	case map[string]any:
		if raw, exists := v["$from"]; exists {
			if len(v) != 1 {
				return nil, fmt.Errorf("%w: $from cannot be combined with literal object fields", ErrInvalid)
			}
			spec, ok := raw.(map[string]any)
			if !ok {
				return nil, fmt.Errorf("%w: $from must contain step and path", ErrInvalid)
			}
			step, stepOK := spec["step"].(string)
			path, pathOK := spec["path"].(string)
			if !stepOK || !pathOK || strings.TrimSpace(step) == "" || strings.TrimSpace(path) == "" || len(spec) != 2 {
				return nil, fmt.Errorf("%w: $from must contain exactly a non-empty step and path", ErrInvalid)
			}
			allowed := false
			for _, dependency := range dependencies {
				if dependency == step {
					allowed = true
					break
				}
			}
			if !allowed {
				return nil, fmt.Errorf("%w: step %q is not declared as a dependency", ErrInvalid, step)
			}
			source, exists := outputs[step]
			if !exists {
				return nil, fmt.Errorf("%w: output from step %q is unavailable", ErrInvalid, step)
			}
			return lookupOutput(source, path)
		}
		out := make(map[string]any, len(v))
		for key, item := range v {
			resolved, err := resolveValue(item, outputs, dependencies)
			if err != nil {
				return nil, fmt.Errorf("input field %q: %w", key, err)
			}
			out[key] = resolved
		}
		return out, nil
	case []any:
		out := make([]any, len(v))
		for i, item := range v {
			resolved, err := resolveValue(item, outputs, dependencies)
			if err != nil {
				return nil, fmt.Errorf("input index %d: %w", i, err)
			}
			out[i] = resolved
		}
		return out, nil
	default:
		return value, nil
	}
}

func lookupOutput(output map[string]any, path string) (any, error) {
	var current any = output
	for _, segment := range strings.Split(path, ".") {
		if segment == "" {
			return nil, fmt.Errorf("%w: output path contains an empty segment", ErrInvalid)
		}
		switch node := current.(type) {
		case map[string]any:
			next, ok := node[segment]
			if !ok {
				return nil, fmt.Errorf("%w: output path %q does not exist", ErrInvalid, path)
			}
			current = next
		case []any:
			index, err := strconv.Atoi(segment)
			if err != nil || index < 0 || index >= len(node) {
				return nil, fmt.Errorf("%w: output path %q has an invalid array index", ErrInvalid, path)
			}
			current = node[index]
		default:
			return nil, fmt.Errorf("%w: output path %q traverses a non-container value", ErrInvalid, path)
		}
	}
	return cloneValue(current), nil
}

func cloneValue(value any) any {
	switch v := value.(type) {
	case map[string]any:
		return cloneMap(v)
	case []any:
		out := make([]any, len(v))
		for i, item := range v {
			out[i] = cloneValue(item)
		}
		return out
	default:
		return v
	}
}

func cloneMap(in map[string]any) map[string]any {
	out := make(map[string]any, len(in))
	for k, v := range in {
		out[k] = cloneValue(v)
	}
	return out
}
