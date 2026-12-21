package capabilitycatalog

import (
 "encoding/json"
 "errors"
 "net/http"
 "strconv"
 "strings"

 "agentman/runtime/go/core/capability"
)

type HTTP struct{store Store; runtime *Runtime}
func NewHTTP(s Store)*HTTP{return &HTTP{store:s}}
func NewRuntimeHTTP(s Store,r *Runtime)*HTTP{return &HTTP{store:s,runtime:r}}
func(h *HTTP)Register(m *http.ServeMux){m.HandleFunc("/v1/capabilities",h.collection);m.HandleFunc("/v1/capabilities/",h.item)}
func tenant(r *http.Request)(string,bool){t:=strings.TrimSpace(r.Header.Get("X-AgentMan-Tenant"));return t,t!=""}
func(h *HTTP)collection(w http.ResponseWriter,r *http.Request){t,ok:=tenant(r);if !ok{http.Error(w,"tenant context required",401);return};switch r.Method{
case http.MethodGet:items,e:=h.store.List(t,r.URL.Query().Get("id"));if e!=nil{http.Error(w,"could not list capabilities",500);return};writeJSON(w,200,map[string]any{"items":items,"count":len(items)})
case http.MethodPost:var d capability.Definition;dec:=json.NewDecoder(http.MaxBytesReader(w,r.Body,1<<20));dec.DisallowUnknownFields();if e:=dec.Decode(&d);e!=nil{http.Error(w,"invalid request body",400);return};rec,e:=h.store.Register(t,d);if errors.Is(e,ErrInvalid){http.Error(w,e.Error(),400);return};if errors.Is(e,ErrConflict){http.Error(w,e.Error(),409);return};if e!=nil{http.Error(w,"could not persist capability",500);return};writeJSON(w,201,rec)
default:w.Header().Set("Allow","GET, POST");http.Error(w,"method not allowed",405)}}
func(h *HTTP)item(w http.ResponseWriter,r *http.Request){t,ok:=tenant(r);if !ok{http.Error(w,"tenant context required",401);return};p:=strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path,"/v1/capabilities/"),"/"),"/");if len(p)<2||p[0]==""||p[1]==""{http.NotFound(w,r);return};id,version:=p[0],p[1]
 if len(p)==2 {if r.Method!=http.MethodGet{w.Header().Set("Allow","GET");http.Error(w,"method not allowed",405);return};rec,e:=h.store.Get(t,id,version);if errors.Is(e,ErrNotFound){http.NotFound(w,r);return};if e!=nil{http.Error(w,"could not read capability",500);return};writeJSON(w,200,rec);return}
 if h.runtime==nil{http.Error(w,"capability execution runtime is not configured",503);return}
 if len(p)==3&&p[2]=="status"&&r.Method==http.MethodGet{v,e:=h.runtime.Status(t,id,version);if e!=nil{http.NotFound(w,r);return};writeJSON(w,200,v);return}
 if len(p)==3&&(p[2]=="activate"||p[2]=="retire")&&r.Method==http.MethodPost{var e error;if p[2]=="activate"{e=h.runtime.Activate(t,id,version)}else{e=h.runtime.Retire(t,id,version)};if errors.Is(e,ErrNotFound){http.NotFound(w,r);return};if e!=nil{http.Error(w,e.Error(),409);return};v,_:=h.runtime.Status(t,id,version);writeJSON(w,200,v);return}
 if len(p)==3&&p[2]=="execute"&&r.Method==http.MethodPost{var in struct{Input map[string]any `json:"input"`};dec:=json.NewDecoder(http.MaxBytesReader(w,r.Body,1<<20));dec.DisallowUnknownFields();if e:=dec.Decode(&in);e!=nil{http.Error(w,"invalid request body",400);return};principal:=strings.TrimSpace(r.Header.Get("X-AgentMan-Principal"));key:=strings.TrimSpace(r.Header.Get("Idempotency-Key"));out,e:=h.runtime.Execute(r.Context(),t,principal,id,version,key,in.Input);if errors.Is(e,ErrDenied){http.Error(w,e.Error(),403);return};if errors.Is(e,ErrSchema)||errors.Is(e,ErrIdempotency){http.Error(w,e.Error(),400);return};if e!=nil{http.Error(w,e.Error(),409);return};writeJSON(w,200,map[string]any{"result":out});return}
 if len(p)==3&&p[2]=="outcomes"&&r.Method==http.MethodGet{limit,_:=strconv.Atoi(r.URL.Query().Get("limit"));if limit<0{limit=0};out:=h.runtime.Outcomes(t,id,limit);writeJSON(w,200,map[string]any{"items":out,"count":len(out)});return}
 w.Header().Set("Allow","GET, POST");http.Error(w,"method not allowed",405)
}
func writeJSON(w http.ResponseWriter,status int,v any){w.Header().Set("Content-Type","application/json; charset=utf-8");w.Header().Set("X-Content-Type-Options","nosniff");w.Header().Set("Cache-Control","no-store");w.WriteHeader(status);_=json.NewEncoder(w).Encode(v)}
