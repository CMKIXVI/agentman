package workflow

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"
)

var (
	ErrNotFound = errors.New("workflow run not found")
	ErrInvalid = errors.New("invalid workflow")
	ErrActionUnavailable = errors.New("workflow action is not registered")
)

type Step struct {
	ID string `json:"id"`
	Name string `json:"name"`
	Action string `json:"action"`
	Input map[string]any `json:"input"`
	DependsOn []string `json:"depends_on,omitempty"`
}
type Definition struct {
	Name string `json:"name"`
	Steps []Step `json:"steps"`
}
type StepResult struct {
	StepID string `json:"step_id"`
	Status string `json:"status"`
	Output map[string]any `json:"output,omitempty"`
	Error string `json:"error,omitempty"`
	StartedAt time.Time `json:"started_at,omitempty"`
	FinishedAt time.Time `json:"finished_at,omitempty"`
}
type Run struct {
	ID string `json:"id"`
	TenantID string `json:"tenant_id"`
	CompanyID string `json:"company_id"`
	Name string `json:"name"`
	Status string `json:"status"`
	Steps []StepResult `json:"steps"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}
var identifier = regexp.MustCompile(`^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$`)
func (d Definition) Validate() error {
	if strings.TrimSpace(d.Name)=="" || len(d.Name)>120 { return fmt.Errorf("%w: name is required (max 120 characters)",ErrInvalid) }
	if len(d.Steps)==0 || len(d.Steps)>50 { return fmt.Errorf("%w: provide between 1 and 50 steps",ErrInvalid) }
	positions:=map[string]int{}
	for i,s:=range d.Steps {
		if !identifier.MatchString(s.ID) { return fmt.Errorf("%w: step IDs must be identifiers",ErrInvalid) }
		if _,exists:=positions[s.ID];exists{return fmt.Errorf("%w: duplicate step ID %q",ErrInvalid,s.ID)}
		if strings.TrimSpace(s.Name)=="" || strings.TrimSpace(s.Action)=="" { return fmt.Errorf("%w: every step needs a name and action",ErrInvalid) }
		positions[s.ID]=i
	}
	for i,s:=range d.Steps { for _,dep:=range s.DependsOn { pos,ok:=positions[dep]; if !ok || pos>=i || dep==s.ID { return fmt.Errorf("%w: dependency %q for step %q must reference an earlier step",ErrInvalid,dep,s.ID) } } }
	return nil
}
