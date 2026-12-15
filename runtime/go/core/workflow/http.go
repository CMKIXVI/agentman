package workflow

import (
	"encoding/json"
	"errors"
	"net/http"
	"strings"
)

type CompanyAuthorizer interface { Get(tenantID,id string)(interface{},error) }
type HTTP struct { engine *Engine; store Store; authorize func(tenant,company string)bool }
func NewHTTP(engine *Engine,store Store,authorize func(string,string)bool)*HTTP{return &HTTP{engine:engine,store:store,authorize:authorize}}
func(h *HTTP) Register(mux *http.ServeMux){mux.HandleFunc("/v1/workflow-runs",h.collection);mux.HandleFunc("/v1/workflow-runs/",h.item)}
type runInput struct { CompanyID string `json:"company_id"`; Definition Definition `json:"workflow"` }
func(h *HTTP) collection(w http.ResponseWriter,r *http.Request){
	tenant:=strings.TrimSpace(r.Header.Get("X-AgentMan-Tenant"));if tenant==""{http.Error(w,"tenant context required",401);return}
	if r.Method==http.MethodGet {company:=strings.TrimSpace(r.URL.Query().Get("company_id"));if company==""||!h.authorize(tenant,company){http.Error(w,"company not found",404);return};items,err:=h.store.List(tenant,company);if err!=nil{http.Error(w,"could not list workflow runs",500);return};writeJSON(w,200,map[string]any{"items":items,"count":len(items)});return}
	if r.Method!=http.MethodPost{w.Header().Set("Allow","GET, POST");http.Error(w,"method not allowed",405);return}
	var in runInput;dec:=json.NewDecoder(http.MaxBytesReader(w,r.Body,1<<20));dec.DisallowUnknownFields();if err:=dec.Decode(&in);err!=nil{http.Error(w,"invalid request body",400);return}
	if in.CompanyID==""||!h.authorize(tenant,in.CompanyID){http.Error(w,"company not found",404);return}
	run,err:=h.engine.Run(r.Context(),tenant,in.CompanyID,in.Definition)
	if errors.Is(err,ErrInvalid){http.Error(w,err.Error(),400);return};if errors.Is(err,ErrActionUnavailable){http.Error(w,err.Error(),422);return};if err!=nil{http.Error(w,err.Error(),422);return};writeJSON(w,201,run)
}
func(h *HTTP)item(w http.ResponseWriter,r *http.Request){if r.Method!=http.MethodGet{w.Header().Set("Allow","GET");http.Error(w,"method not allowed",405);return};tenant:=strings.TrimSpace(r.Header.Get("X-AgentMan-Tenant"));if tenant==""{http.Error(w,"tenant context required",401);return};id:=strings.Trim(strings.TrimPrefix(r.URL.Path,"/v1/workflow-runs/"),"/");if id==""||strings.Contains(id,"/"){http.NotFound(w,r);return};run,err:=h.store.Get(tenant,id);if err!=nil{http.NotFound(w,r);return};if !h.authorize(tenant,run.CompanyID){http.NotFound(w,r);return};writeJSON(w,200,run)}
