package company

import (
 "errors"
 "fmt"
 "regexp"
 "strings"
 "time"
)

var slugPattern = regexp.MustCompile(`^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$`)
var ErrNotFound = errors.New("company not found")
var ErrConflict = errors.New("company slug already exists for tenant")
var ErrForbidden = errors.New("company does not belong to tenant")

type Department struct { ID string `json:"id"`; Name string `json:"name"`; Slug string `json:"slug"` }
type Agent struct { ID string `json:"id"`; DepartmentID string `json:"department_id"`; Name string `json:"name"`; Role string `json:"role"`; Kind string `json:"kind"`; ParentID string `json:"parent_id,omitempty"`; Capabilities []string `json:"capabilities"`; Status string `json:"status"`; Version int `json:"version"` }
type Company struct { ID string `json:"id"`; TenantID string `json:"tenant_id"`; Name string `json:"name"`; Slug string `json:"slug"`; Industry string `json:"industry,omitempty"`; Departments []Department `json:"departments"`; Agents []Agent `json:"agents"`; CreatedAt time.Time `json:"created_at"`; UpdatedAt time.Time `json:"updated_at"` }
type CreateInput struct { TenantID string `json:"tenant_id"`; Name string `json:"name"`; Slug string `json:"slug"`; Industry string `json:"industry"`; Departments []string `json:"departments"` }

func (in CreateInput) Validate() error {
 if strings.TrimSpace(in.TenantID)=="" { return errors.New("tenant_id is required") }
 if strings.TrimSpace(in.Name)=="" || len(in.Name)>120 { return errors.New("name is required and must be at most 120 characters") }
 if !slugPattern.MatchString(in.Slug) { return errors.New("slug must be lowercase letters, numbers, and hyphens") }
 if len(in.Departments)==0 { return errors.New("at least one department is required") }
 seen:=map[string]bool{}
 for _,d:=range in.Departments { s:=normalize(d); if s=="" { return errors.New("department names cannot be empty") }; if seen[s] { return fmt.Errorf("duplicate department: %s",d) }; seen[s]=true }
 return nil
}
func normalize(s string) string { return strings.ToLower(strings.Join(strings.Fields(strings.TrimSpace(s))," ")) }
