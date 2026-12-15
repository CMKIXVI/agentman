package main

import ("log";"net/http";"os";"path/filepath";"agentman/runtime/go/core/company")
func main(){path:=os.Getenv("AGENTMAN_DATA_FILE");if path==""{path=filepath.Join(".agentman","agentman.json")};store,err:=company.NewFileStore(path);if err!=nil{log.Fatalf("open local AgentMan store: %v",err)};addr:=os.Getenv("AGENTMAN_ADDR");if addr==""{addr="127.0.0.1:8787"};log.Printf("AgentMan local API listening on http://%s",addr);log.Fatal(http.ListenAndServe(addr,company.NewAPI(store).Handler()))}
