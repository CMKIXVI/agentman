package capabilitycatalog

import (
 "context"
 "errors"
 "path/filepath"
 "testing"

 "agentman/runtime/go/core/capability"
)

func TestRuntimeLifecycleAuthorizationSchemasAndDurableOutcomes(t *testing.T) {
 path:=filepath.Join(t.TempDir(),"catalog.json")
 catalog,err:=NewFileStore(path);if err!=nil{t.Fatal(err)}
 def:=capability.Definition{ID:"normalize",Name:"Normalize",Version:"1.0.0",Type:capability.TypeAtomic,
  Input:capability.Input{Parameters:map[string]any{"type":"object","required":[]any{"value"},"properties":map[string]any{"value":map[string]any{"type":"string"}},"additionalProperties":false}},
  Output:capability.Output{Result:map[string]any{"type":"string"}}}
 if _,err=catalog.Register("tenant-a",def);err!=nil{t.Fatal(err)}
 allowed:=true
 statePath:=filepath.Join(t.TempDir(),"runtime.json")
 runtime,err:=NewRuntime(catalog,statePath,func(tenant,principal,id,version string)bool{return allowed&&tenant=="tenant-a"&&principal=="operator"});if err!=nil{t.Fatal(err)}
 if _,err=runtime.Resolve("tenant-a","normalize","");!errors.Is(err,ErrInactive){t.Fatalf("draft resolved: %v",err)}
 if err=runtime.RegisterHandler("normalize",func(_ context.Context,input map[string]any)(any,error){return input["value"].(string)+"!",nil});err!=nil{t.Fatal(err)}
 if err=runtime.Activate("tenant-a","normalize","1.0.0");err!=nil{t.Fatal(err)}
 if _,err=runtime.Execute(context.Background(),"tenant-b","operator","normalize","","",map[string]any{"value":"x"});!errors.Is(err,ErrInactive){t.Fatalf("cross-tenant resolve: %v",err)}
 if _,err=runtime.Execute(context.Background(),"tenant-a","guest","normalize","","",map[string]any{"value":"x"});!errors.Is(err,ErrDenied){t.Fatalf("unauthorized execution: %v",err)}
 if _,err=runtime.Execute(context.Background(),"tenant-a","operator","normalize","","",map[string]any{"value":42});!errors.Is(err,ErrSchema){t.Fatalf("invalid input: %v",err)}
 out,err:=runtime.Execute(context.Background(),"tenant-a","operator","normalize","","once",map[string]any{"value":"ok"});if err!=nil||out!="ok!"{t.Fatalf("output=%v err=%v",out,err)}
 replay,err:=runtime.Execute(context.Background(),"tenant-a","operator","normalize","","once",map[string]any{"value":"ok"});if err!=nil||replay!="ok!"{t.Fatalf("replay=%v err=%v",replay,err)}
 if _,err=runtime.Execute(context.Background(),"tenant-a","operator","normalize","","once",map[string]any{"value":"different"});!errors.Is(err,ErrIdempotency){t.Fatalf("idempotency mismatch: %v",err)}
 runtime,err=NewRuntime(catalog,statePath,func(string,string,string,string)bool{return true});if err!=nil{t.Fatal(err)}
 outcomes:=runtime.Outcomes("tenant-a","normalize",10);if len(outcomes)!=1||outcomes[0].Status!="succeeded"{t.Fatalf("outcomes=%+v",outcomes)}
 if err=runtime.Retire("tenant-a","normalize","1.0.0");err!=nil{t.Fatal(err)}
 if _,err=runtime.Resolve("tenant-a","normalize","");!errors.Is(err,ErrInactive){t.Fatalf("retired version resolved: %v",err)}
}

func TestRuntimeDependencyMustBeActiveBeforeActivation(t *testing.T) {
 catalog,_:=NewFileStore(filepath.Join(t.TempDir(),"catalog.json"))
 for _,id:=range []string{"base","child"}{if _,err:=catalog.Register("t",capability.Definition{ID:id,Name:id,Version:"1.0.0"});err!=nil{t.Fatal(err)}}
 runtime,_:=NewRuntime(catalog,filepath.Join(t.TempDir(),"runtime.json"),func(string,string,string,string)bool{return true})
 _=runtime.RegisterHandler("base",func(context.Context,map[string]any)(any,error){return nil,nil})
 _=runtime.RegisterHandler("child",func(context.Context,map[string]any)(any,error){return nil,nil})
 if err:=runtime.SetDependencies("t","child","1.0.0",[]Dependency{{ID:"base",Version:"1.0.0"}});err!=nil{t.Fatal(err)}
 if err:=runtime.Activate("t","child","1.0.0");!errors.Is(err,ErrDependency){t.Fatalf("activation without dependency: %v",err)}
 if err:=runtime.Activate("t","base","1.0.0");err!=nil{t.Fatal(err)}
 if err:=runtime.Activate("t","child","1.0.0");err!=nil{t.Fatal(err)}
}
