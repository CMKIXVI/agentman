package capabilitycatalog

import (
 "context"
 "encoding/json"
 "errors"
 "fmt"
 "os"
 "path/filepath"
 "sort"
 "strings"
 "sync"
 "time"

 "agentman/runtime/go/core/capability"
)

var (
 ErrInactive = errors.New("capability version is not active")
 ErrRetired = errors.New("capability version is retired")
 ErrDenied = errors.New("capability execution is not authorized")
 ErrDependency = errors.New("capability dependency is unavailable")
 ErrSchema = errors.New("capability schema validation failed")
 ErrActionUnavailable = errors.New("capability handler unavailable")
 ErrIdempotency = errors.New("idempotency key was reused for a different request")
)

type State string
const ( StateDraft State = "draft"; StateActive State = "active"; StateRetired State = "retired" )
type Dependency struct { ID string `json:"id"`; Version string `json:"version"` }
type Outcome struct { TenantID string `json:"tenant_id"`; CapabilityID string `json:"capability_id"`; Version string `json:"version"`; ExecutionID string `json:"execution_id"`; IdempotencyKey string `json:"idempotency_key,omitempty"`; Status string `json:"status"`; Output any `json:"output,omitempty"`; Error string `json:"error,omitempty"`; StartedAt time.Time `json:"started_at"`; FinishedAt time.Time `json:"finished_at"` }
type Lifecycle struct { State State `json:"state"`; Dependencies []Dependency `json:"dependencies,omitempty"`; UpdatedAt time.Time `json:"updated_at"` }
type stateFile struct { Lifecycle map[string]Lifecycle `json:"lifecycle"`; Outcomes []Outcome `json:"outcomes"`; Idempotency map[string]string `json:"idempotency"` }
type Handler func(context.Context, map[string]any)(any,error)
type Authorizer func(tenant, principal, capabilityID, version string) bool
type Runtime struct { mu sync.Mutex; catalog Store; path string; handlers map[string]Handler; authorize Authorizer; state stateFile; now func()time.Time }

func NewRuntime(catalog Store,path string,authorize Authorizer)(*Runtime,error){
 if catalog==nil||strings.TrimSpace(path)=="" {return nil,os.ErrInvalid}
 r:=&Runtime{catalog:catalog,path:path,handlers:map[string]Handler{},authorize:authorize,now:time.Now,state:stateFile{Lifecycle:map[string]Lifecycle{},Outcomes:[]Outcome{},Idempotency:map[string]string{}}}
 b,e:=os.ReadFile(path);if e!=nil&&!os.IsNotExist(e){return nil,e};if e==nil{if e=json.Unmarshal(b,&r.state);e!=nil{return nil,fmt.Errorf("decode capability runtime state: %w",e)}}
 if r.state.Lifecycle==nil{r.state.Lifecycle=map[string]Lifecycle{}};if r.state.Outcomes==nil{r.state.Outcomes=[]Outcome{}};if r.state.Idempotency==nil{r.state.Idempotency=map[string]string{}}
 return r,nil
}
func(r *Runtime) RegisterHandler(id string,h Handler)error{if strings.TrimSpace(id)==""||h==nil{return fmt.Errorf("%w: handler ID and function required",ErrInvalid)};r.mu.Lock();defer r.mu.Unlock();if _,ok:=r.handlers[id];ok{return fmt.Errorf("%w: handler already registered",ErrConflict)};r.handlers[id]=h;return nil}
func(r *Runtime) key(t,id,v string)string{return recordKey(t,id,v)}
func(r *Runtime) save(next stateFile)error{if e:=os.MkdirAll(filepath.Dir(r.path),0700);e!=nil{return e};b,e:=json.MarshalIndent(next,"","  ");if e!=nil{return e};f,e:=os.CreateTemp(filepath.Dir(r.path),".capability-state-*.tmp");if e!=nil{return e};name:=f.Name();defer os.Remove(name);if e=f.Chmod(0600);e==nil{_,e=f.Write(b)};if e==nil{e=f.Sync()};ce:=f.Close();if e==nil{e=ce};if e!=nil{return e};return os.Rename(name,r.path)}
func(r *Runtime) mutate(fn func(*stateFile)error)error{r.mu.Lock();defer r.mu.Unlock();n:=stateFile{Lifecycle:map[string]Lifecycle{},Outcomes:append([]Outcome(nil),r.state.Outcomes...),Idempotency:map[string]string{}};for k,v:=range r.state.Lifecycle{n.Lifecycle[k]=v};for k,v:=range r.state.Idempotency{n.Idempotency[k]=v};if e:=fn(&n);e!=nil{return e};if e:=r.save(n);e!=nil{return e};r.state=n;return nil}
func(r *Runtime) SetDependencies(tenant,id,version string,deps []Dependency)error{if _,e:=r.catalog.Get(tenant,id,version);e!=nil{return e};seen:=map[string]bool{};for _,d:=range deps{if d.ID==""||!validVersion(d.Version)||d.ID==id&&d.Version==version||seen[d.ID+"@"+d.Version]{return fmt.Errorf("%w: invalid or duplicate dependency",ErrInvalid)};seen[d.ID+"@"+d.Version]=true;if _,e:=r.catalog.Get(tenant,d.ID,d.Version);e!=nil{return fmt.Errorf("%w: %s@%s",ErrDependency,d.ID,d.Version)}};return r.mutate(func(s *stateFile)error{k:=r.key(tenant,id,version);v:=s.Lifecycle[k];if v.State==StateActive{return fmt.Errorf("%w: deactivate before changing dependencies",ErrInvalid)};v.Dependencies=append([]Dependency(nil),deps...);v.UpdatedAt=r.now().UTC();s.Lifecycle[k]=v;return nil})}
func(r *Runtime) Activate(tenant,id,version string)error{if _,e:=r.catalog.Get(tenant,id,version);e!=nil{return e};return r.mutate(func(s *stateFile)error{k:=r.key(tenant,id,version);v:=s.Lifecycle[k];if v.State==StateRetired{return ErrRetired};if _,ok:=r.handlers[id];!ok{return fmt.Errorf("%w: no handler registered for %s",ErrActionUnavailable,id)};for _,d:=range v.Dependencies{dk:=r.key(tenant,d.ID,d.Version);if s.Lifecycle[dk].State!=StateActive{return fmt.Errorf("%w: %s@%s",ErrDependency,d.ID,d.Version)}};v.State=StateActive;v.UpdatedAt=r.now().UTC();s.Lifecycle[k]=v;return nil})}
func(r *Runtime) Retire(tenant,id,version string)error{return r.mutate(func(s *stateFile)error{k:=r.key(tenant,id,version);v,ok:=s.Lifecycle[k];if !ok{return ErrNotFound};v.State=StateRetired;v.UpdatedAt=r.now().UTC();s.Lifecycle[k]=v;return nil})}
func(r *Runtime) Status(tenant,id,version string)(Lifecycle,error){if _,e:=r.catalog.Get(tenant,id,version);e!=nil{return Lifecycle{},e};r.mu.Lock();defer r.mu.Unlock();v,ok:=r.state.Lifecycle[r.key(tenant,id,version)];if !ok{v.State=StateDraft};return v,nil}
func(r *Runtime) Resolve(tenant,id,version string)(Record,error){items,e:=r.catalog.List(tenant,id);if e!=nil{return Record{},e};r.mu.Lock();defer r.mu.Unlock();if version!=""{for _,v:=range items{if v.Definition.Version==version{if r.state.Lifecycle[r.key(tenant,id,version)].State!=StateActive{return Record{},ErrInactive};return v,nil}};return Record{},ErrNotFound};for i:=len(items)-1;i>=0;i--{if r.state.Lifecycle[r.key(tenant,id,items[i].Definition.Version)].State==StateActive{return items[i],nil}};return Record{},ErrInactive}
func validateSchema(schema any,value any)error{m,ok:=schema.(map[string]any);if !ok||len(m)==0{return nil};typ,_:=m["type"].(string);valid:=true;switch typ{case "object":_,valid=value.(map[string]any);case "array":_,valid=value.([]any);case "string":_,valid=value.(string);case "boolean":_,valid=value.(bool);case "number","integer":switch value.(type){case float64,float32,int,int64,uint64:default:valid=false};case "null":valid=value==nil};if !valid{return fmt.Errorf("%w: expected %s",ErrSchema,typ)};if obj,ok:=value.(map[string]any);ok{if req,ok:=m["required"].([]any);ok{for _,raw:=range req{k,ok:=raw.(string);if !ok{return fmt.Errorf("%w: invalid required declaration",ErrSchema)};if _,exists:=obj[k];!exists{return fmt.Errorf("%w: missing field %s",ErrSchema,k)}}};if props,ok:=m["properties"].(map[string]any);ok{for k,v:=range obj{if ps,exists:=props[k];exists{if e:=validateSchema(ps,v);e!=nil{return fmt.Errorf("%s: %w",k,e)}}else if m["additionalProperties"]==false{return fmt.Errorf("%w: unexpected field %s",ErrSchema,k)}}}};if arr,ok:=value.([]any);ok{if item,exists:=m["items"];exists{for i,v:=range arr{if e:=validateSchema(item,v);e!=nil{return fmt.Errorf("item %d: %w",i,e)}}}};return nil}
func(r *Runtime) Execute(ctx context.Context,tenant,principal,id,version,key string,input map[string]any)(any,error){
 rec,e:=r.Resolve(tenant,id,version);if e!=nil{return nil,e};if r.authorize==nil||!r.authorize(tenant,principal,id,rec.Definition.Version){return nil,ErrDenied}
 if e=validateSchema(rec.Definition.Input.Parameters,input);e!=nil{return nil,e}
 r.mu.Lock();life:=r.state.Lifecycle[r.key(tenant,id,rec.Definition.Version)];handler:=r.handlers[id];if life.State!=StateActive{r.mu.Unlock();return nil,ErrInactive};for _,d:=range life.Dependencies{if r.state.Lifecycle[r.key(tenant,d.ID,d.Version)].State!=StateActive{r.mu.Unlock();return nil,ErrDependency}}
 fingerprintBytes,_:=json.Marshal(input);fingerprint:=string(fingerprintBytes);if key!=""{ik:=r.key(tenant,id,rec.Definition.Version)+"\x00"+key;if old,ok:=r.state.Idempotency[ik];ok{if old!=fingerprint{r.mu.Unlock();return nil,ErrIdempotency};for i:=len(r.state.Outcomes)-1;i>=0;i--{o:=r.state.Outcomes[i];if o.TenantID==tenant&&o.CapabilityID==id&&o.Version==rec.Definition.Version&&o.IdempotencyKey==key{r.mu.Unlock();if o.Status=="succeeded"{return o.Output,nil};return nil,errors.New(o.Error)}}}};r.mu.Unlock()
 started:=r.now().UTC();out,runErr:=handler(ctx,input);if runErr==nil{runErr=validateSchema(rec.Definition.Output.Result,out)}
 outcome:=Outcome{TenantID:tenant,CapabilityID:id,Version:rec.Definition.Version,ExecutionID:fmt.Sprintf("%d-%s",started.UnixNano(),id),IdempotencyKey:key,Status:"succeeded",Output:out,StartedAt:started,FinishedAt:r.now().UTC()};if runErr!=nil{outcome.Status="failed";outcome.Error=runErr.Error();outcome.Output=nil}
 saveErr:=r.mutate(func(s *stateFile)error{if key!=""{ik:=r.key(tenant,id,rec.Definition.Version)+"\x00"+key;if old,ok:=s.Idempotency[ik];ok&&old!=fingerprint{return ErrIdempotency};s.Idempotency[ik]=fingerprint};s.Outcomes=append(s.Outcomes,outcome);return nil})
 if saveErr!=nil{return nil,fmt.Errorf("persist capability outcome: %w",saveErr)};if runErr!=nil{return nil,runErr};return out,nil
}
func(r *Runtime) Outcomes(tenant,id string,limit int)[]Outcome{r.mu.Lock();defer r.mu.Unlock();out:=[]Outcome{};for _,o:=range r.state.Outcomes{if o.TenantID==tenant&&(id==""||o.CapabilityID==id){out=append(out,o)}};sort.Slice(out,func(i,j int)bool{return out[i].StartedAt.After(out[j].StartedAt)});if limit>0&&len(out)>limit{out=out[:limit]};return out}
