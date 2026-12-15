package workflow

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)
func testEngine(t *testing.T)(*Engine,*FileStore){t.Helper();s,err:=NewFileStore(filepath.Join(t.TempDir(),"runs.json"));if err!=nil{t.Fatal(err)};e:=NewEngine(s);if err=e.Register("text.uppercase",func(_ context.Context,in map[string]any)(map[string]any,error){v,ok:=in["text"].(string);if !ok{return nil,errors.New("text is required")};return map[string]any{"text":strings.ToUpper(v)},nil});err!=nil{t.Fatal(err)};return e,s}
func TestRunPersistsOrderedDAGAndTenantIsolation(t *testing.T){e,s:=testEngine(t);d:=Definition{Name:"Release preparation",Steps:[]Step{{ID:"draft",Name:"Draft",Action:"text.uppercase",Input:map[string]any{"text":"release notes"}},{ID:"review",Name:"Review",Action:"text.uppercase",Input:map[string]any{"text":"approved"},DependsOn:[]string{"draft"}}}};r,err:=e.Run(context.Background(),"tenant-a","company-a",d);if err!=nil{t.Fatal(err)};if r.Status!="succeeded"||r.Steps[0].Output["text"]!="RELEASE NOTES"{t.Fatalf("unexpected run: %#v",r)};if _,err=s.Get("tenant-b",r.ID);!errors.Is(err,ErrNotFound){t.Fatalf("cross-tenant read: %v",err)};reopened,err:=NewFileStore(s.path);if err!=nil{t.Fatal(err)};got,err:=reopened.Get("tenant-a",r.ID);if err!=nil||got.Status!="succeeded"{t.Fatalf("restart recovery: %#v %v",got,err)}}
func TestValidationRejectsCyclesAndMissingActions(t *testing.T){e,_:=testEngine(t);cycle:=Definition{Name:"Cycle",Steps:[]Step{{ID:"a",Name:"A",Action:"text.uppercase",DependsOn:[]string{"b"}},{ID:"b",Name:"B",Action:"text.uppercase",DependsOn:[]string{"a"}}}};if !errors.Is(cycle.Validate(),ErrInvalid){t.Fatal("cycle accepted")};_,err:=e.Run(context.Background(),"t","c",Definition{Name:"Unknown",Steps:[]Step{{ID:"a",Name:"A",Action:"missing"}}});if !errors.Is(err,ErrActionUnavailable){t.Fatalf("expected unavailable action, got %v",err)}}
func TestFailureStopsDependentSteps(t *testing.T){e,s:=testEngine(t);_ = e.Register("text.fail",func(context.Context,map[string]any)(map[string]any,error){return nil,errors.New("deliberate failure")});r,err:=e.Run(context.Background(),"t","c",Definition{Name:"Failure",Steps:[]Step{{ID:"a",Name:"A",Action:"text.fail"},{ID:"b",Name:"B",Action:"text.uppercase",DependsOn:[]string{"a"}}}});if err==nil||r.Status!="failed"||r.Steps[1].Status!="skipped"{t.Fatalf("failure semantics: %#v %v",r,err)};stored,_:=s.Get("t",r.ID);if stored.Status!="failed"{t.Fatal("failure was not persisted")}}
func TestWorkflowHTTPEnforcesCompanyTenant(t *testing.T){e,s:=testEngine(t);mux:=http.NewServeMux();h:=NewHTTP(e,s,func(tenant,company string)bool{return tenant=="t1"&&company=="c1"});h.Register(mux);req:=httptest.NewRequest("POST","/v1/workflow-runs",strings.NewReader(`{"company_id":"c2","workflow":{"name":"No","steps":[{"id":"a","name":"A","action":"text.uppercase"}]}}`));req.Header.Set("X-AgentMan-Tenant","t1");w:=httptest.NewRecorder();mux.ServeHTTP(w,req);if w.Code!=404{t.Fatalf("expected tenant authorization, got %d",w.Code)}}
