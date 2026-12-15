package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"agentman/runtime/go/core/company"
	"agentman/runtime/go/core/workflow"
)

func main() {
	dataDir := os.Getenv("AGENTMAN_DATA_DIR")
	if dataDir == "" { dataDir = ".agentman" }
	companyPath := os.Getenv("AGENTMAN_DATA_FILE")
	if companyPath == "" { companyPath = filepath.Join(dataDir, "agentman.json") }
	runPath := os.Getenv("AGENTMAN_RUNS_FILE")
	if runPath == "" { runPath = filepath.Join(dataDir, "workflow-runs.json") }

	companies, err := company.NewFileStore(companyPath)
	if err != nil { log.Fatalf("open local AgentMan company store: %v", err) }
	runs, err := workflow.NewFileStore(runPath)
	if err != nil { log.Fatalf("open local AgentMan workflow store: %v", err) }

	engine := workflow.NewEngine(runs)
	mustRegister := func(name string, action workflow.Action) {
		if err := engine.Register(name, action); err != nil { log.Fatalf("register workflow action %s: %v", name, err) }
	}
	mustRegister("text.uppercase", func(_ context.Context, input map[string]any) (map[string]any, error) {
		value, ok := input["text"].(string)
		if !ok { return nil, os.ErrInvalid }
		return map[string]any{"text": strings.ToUpper(value)}, nil
	})
	mustRegister("text.prefix", func(_ context.Context, input map[string]any) (map[string]any, error) {
		value, ok := input["text"].(string)
		prefix, prefixOK := input["prefix"].(string)
		if !ok || !prefixOK { return nil, os.ErrInvalid }
		return map[string]any{"text": prefix + value}, nil
	})

	mux := http.NewServeMux()
	mux.Handle("/", company.NewAPI(companies).Handler())
	workflow.NewHTTP(engine, runs, func(tenant, companyID string) bool {
		_, err := companies.Get(tenant, companyID)
		return err == nil
	}).Register(mux)

	addr := os.Getenv("AGENTMAN_ADDR")
	if addr == "" { addr = "127.0.0.1:8787" }
	server := &http.Server{
		Addr: addr, Handler: mux, ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout: 15 * time.Second, WriteTimeout: 30 * time.Second,
		IdleTimeout: 60 * time.Second, MaxHeaderBytes: 1 << 20,
	}
	log.Printf("AgentMan local API listening on http://%s", addr)
	log.Fatal(server.ListenAndServe())
}
