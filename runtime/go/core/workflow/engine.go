package workflow

import (
	"context"
	"fmt"
	"strings"
	"time"
	"crypto/rand"
	"encoding/hex"
)

type Action func(context.Context,map[string]any)(map[string]any,error)
type Engine struct { store Store; actions map[string]Action; now func()time.Time }
func NewEngine(store Store)*Engine{return &Engine{store:store,actions:map[string]Action{},now:time.Now}}
func(e *Engine) Register(name string,action Action)error{if strings.TrimSpace(name)==""||action==nil{return fmt.Errorf("action name and implementation are required")};if _,ok:=e.actions[name];ok{return fmt.Errorf("action %q already registered",name)};e.actions[name]=action;return nil}
func(e *Engine) Run(ctx context.Context,tenant,company string,d Definition)(Run,error){
	if strings.TrimSpace(tenant)==""||strings.TrimSpace(company)==""{return Run{},fmt.Errorf("%w: tenant and company are required",ErrInvalid)}
	if err:=d.Validate();err!=nil{return Run{},err}
	for _,s:=range d.Steps{if _,ok:=e.actions[s.Action];!ok{return Run{},fmt.Errorf("%w: %s",ErrActionUnavailable,s.Action)}}
	idBytes:=make([]byte,16);if _,err:=rand.Read(idBytes);err!=nil{return Run{},err}
	now:=e.now().UTC();run:=Run{ID:hex.EncodeToString(idBytes),TenantID:tenant,CompanyID:company,Name:strings.TrimSpace(d.Name),Status:"running",CreatedAt:now,UpdatedAt:now,Steps:make([]StepResult,len(d.Steps))}
	for i,s:=range d.Steps{run.Steps[i]=StepResult{StepID:s.ID,Status:"queued"}}
	var err error
	run,err=e.store.Create(run);if err!=nil{return Run{},err}
	for i,s:=range d.Steps {
		start:=e.now().UTC();run.Steps[i].Status="running";run.Steps[i].StartedAt=start;run.UpdatedAt=start
		if err=e.store.Update(run);err!=nil{return run,err}
		output,actionErr:=e.actions[s.Action](ctx,cloneMap(s.Input))
		finish:=e.now().UTC();run.Steps[i].FinishedAt=finish
		if actionErr!=nil{
			run.Steps[i].Status="failed";run.Steps[i].Error=actionErr.Error()
			for j:=i+1;j<len(run.Steps);j++{run.Steps[j].Status="skipped";run.Steps[j].FinishedAt=finish}
			run.Status="failed";run.UpdatedAt=finish
			if persistErr:=e.store.Update(run);persistErr!=nil{return run,fmt.Errorf("step %s failed (%v); persist failure state: %w",s.ID,actionErr,persistErr)}
			return run,fmt.Errorf("step %s failed: %w",s.ID,actionErr)
		}
		run.Steps[i].Status="succeeded";run.Steps[i].Output=output;run.UpdatedAt=finish
		if err=e.store.Update(run);err!=nil{return run,err}
	}
	run.Status="succeeded";run.UpdatedAt=e.now().UTC()
	if err=e.store.Update(run);err!=nil{return run,err}
	return run,nil
}
func cloneMap(in map[string]any)map[string]any{out:=map[string]any{};for k,v:=range in{out[k]=v};return out}
