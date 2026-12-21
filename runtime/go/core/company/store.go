package company

import ("encoding/json"; "os"; "path/filepath"; "sort"; "sync")

type Store interface { Create(Company)(Company,error); Get(tenantID,id string)(Company,error); List(tenantID string)([]Company,error) }
type FileStore struct { mu sync.RWMutex; path string; companies map[string]Company }
func NewFileStore(path string)(*FileStore,error) { if path=="" { return nil,os.ErrInvalid }; s:=&FileStore{path:path,companies:map[string]Company{}}; b,err:=os.ReadFile(path); if err!=nil && !os.IsNotExist(err) { return nil,err }; if err==nil { if err=json.Unmarshal(b,&s.companies); err!=nil { return nil,err }; if s.companies==nil { s.companies=map[string]Company{} } }; return s,nil }
func(s *FileStore) persist(next map[string]Company)error { if err:=os.MkdirAll(filepath.Dir(s.path),0700); err!=nil{return err}; b,err:=json.MarshalIndent(next,"","  "); if err!=nil{return err}; f,err:=os.CreateTemp(filepath.Dir(s.path),".agentman-*.tmp"); if err!=nil{return err}; name:=f.Name(); defer os.Remove(name); if err=f.Chmod(0600); err==nil { _,err=f.Write(b) }; if err==nil { err=f.Sync() }; closeErr:=f.Close(); if err==nil { err=closeErr }; if err!=nil{return err}; return os.Rename(name,s.path) }
func(s *FileStore) Create(c Company)(Company,error) { s.mu.Lock(); defer s.mu.Unlock(); for _,old:=range s.companies { if old.TenantID==c.TenantID && old.Slug==c.Slug { return Company{},ErrConflict } }; next:=make(map[string]Company,len(s.companies)+1); for k,v:=range s.companies { next[k]=v }; next[c.ID]=c; if err:=s.persist(next); err!=nil{return Company{},err}; s.companies=next; return c,nil }
func(s *FileStore) Get(tenantID,id string)(Company,error) { s.mu.RLock(); defer s.mu.RUnlock(); c,ok:=s.companies[id]; if !ok{return Company{},ErrNotFound}; if c.TenantID!=tenantID{return Company{},ErrForbidden}; return c,nil }
func(s *FileStore) List(tenantID string)([]Company,error) { s.mu.RLock(); defer s.mu.RUnlock(); out:=[]Company{}; for _,c:=range s.companies { if c.TenantID==tenantID { out=append(out,c) } }; sort.Slice(out,func(i,j int)bool{return out[i].CreatedAt.Before(out[j].CreatedAt)}); return out,nil }
