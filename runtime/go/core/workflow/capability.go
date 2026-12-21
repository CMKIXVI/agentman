package workflow

import (
 "context"
 "fmt"
 "strings"
 "agentman/runtime/go/core/capabilitycatalog"
)

// RegisterCapabilityAction binds one governed capability to a workflow action.
// Tenant and principal come from trusted request context, never step input.
func RegisterCapabilityAction(engine *Engine,runtime *capabilitycatalog.Runtime,tenant,principal,id string) error {
 if engine==nil||runtime==nil||strings.TrimSpace(tenant)==""||strings.TrimSpace(principal)==""||strings.TrimSpace(id)=="" { return fmt.Errorf("engine, runtime, tenant, principal and capability ID are required") }
 return engine.Register("capability:"+id,func(ctx context.Context,input map[string]any)(map[string]any,error){
  args:=make(map[string]any,len(input));for k,v:=range input{if k!="_capability_version"{args[k]=v}}
  version,_:=input["_capability_version"].(string)
  output,err:=runtime.Execute(ctx,tenant,principal,id,version,"",args);if err!=nil{return nil,err}
  return map[string]any{"result":output,"capability_id":id},nil
 })
}
