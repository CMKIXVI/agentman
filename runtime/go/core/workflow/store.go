package workflow

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"sync"
)

type Store interface {
	Create(Run) (Run,error)
	Update(Run) error
	Get(tenantID,id string) (Run,error)
	List(tenantID,companyID string) ([]Run,error)
}
type FileStore struct { mu sync.RWMutex; path string; runs map[string]Run }
func NewFileStore(path string) (*FileStore,error) {
	if path=="" { return nil,os.ErrInvalid }
	s:=&FileStore{path:path,runs:map[string]Run{}}
	b,err:=os.ReadFile(path)
	if err!=nil && !os.IsNotExist(err) {return nil,err}
	if err==nil {if err=json.Unmarshal(b,&s.runs);err!=nil{return nil,err};if s.runs==nil{s.runs=map[string]Run{}}}
	return s,nil
}
func(s *FileStore) persist(next map[string]Run) error {
	if err:=os.MkdirAll(filepath.Dir(s.path),0700);err!=nil{return err}
	b,err:=json.MarshalIndent(next,"","  ");if err!=nil{return err}
	f,err:=os.CreateTemp(filepath.Dir(s.path),".runs-*.tmp");if err!=nil{return err}
	name:=f.Name();defer os.Remove(name)
	if err=f.Chmod(0600);err==nil{_,err=f.Write(b)};if err==nil{err=f.Sync()};closeErr:=f.Close();if err==nil{err=closeErr};if err!=nil{return err}
	return os.Rename(name,s.path)
}
func(s *FileStore) Create(r Run)(Run,error){s.mu.Lock();defer s.mu.Unlock();next:=make(map[string]Run,len(s.runs)+1);for k,v:=range s.runs{next[k]=v};if _,ok:=next[r.ID];ok{return Run{},os.ErrExist};next[r.ID]=r;if err:=s.persist(next);err!=nil{return Run{},err};s.runs=next;return r,nil}
func(s *FileStore) Update(r Run)error{s.mu.Lock();defer s.mu.Unlock();old,ok:=s.runs[r.ID];if !ok{return ErrNotFound};if old.TenantID!=r.TenantID{return ErrNotFound};next:=make(map[string]Run,len(s.runs));for k,v:=range s.runs{next[k]=v};next[r.ID]=r;if err:=s.persist(next);err!=nil{return err};s.runs=next;return nil}
func(s *FileStore) Get(tenant,id string)(Run,error){s.mu.RLock();defer s.mu.RUnlock();r,ok:=s.runs[id];if !ok||r.TenantID!=tenant{return Run{},ErrNotFound};return r,nil}
func(s *FileStore) List(tenant,company string)([]Run,error){s.mu.RLock();defer s.mu.RUnlock();out:=[]Run{};for _,r:=range s.runs{if r.TenantID==tenant&&r.CompanyID==company{out=append(out,r)}};sort.Slice(out,func(i,j int)bool{return out[i].CreatedAt.Before(out[j].CreatedAt)});return out,nil}
