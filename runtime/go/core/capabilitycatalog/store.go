package capabilitycatalog

import (
 "encoding/json"
 "errors"
 "fmt"
 "os"
 "path/filepath"
 "sort"
 "strconv"
 "strings"
 "sync"
 "agentman/runtime/go/core/capability"
)
var ErrNotFound=errors.New("capability definition not found")
var ErrConflict=errors.New("capability version already exists")
var ErrInvalid=errors.New("invalid capability definition")
type Record struct { TenantID string `json:"tenant_id"`; Definition capability.Definition `json:"definition"` }
type Store interface { Register(string,capability.Definition)(Record,error); Get(string,string,string)(Record,error); List(string,string)([]Record,error) }
type FileStore struct { mu sync.RWMutex; path string; records map[string]Record }
func NewFileStore(path string)(*FileStore,error){
 if strings.TrimSpace(path)==""{return nil,os.ErrInvalid};s:=&FileStore{path:path,records:map[string]Record{}}
 b,err:=os.ReadFile(path);if err!=nil&&!os.IsNotExist(err){return nil,err};if err==nil{if err=json.Unmarshal(b,&s.records);err!=nil{return nil,fmt.Errorf("decode capability catalog: %w",err)};if s.records==nil{s.records=map[string]Record{}}};return s,nil
}
func recordKey(t,id,v string)string{return t+"\x00"+id+"\x00"+v}
func validVersion(v string)bool{p:=strings.Split(v,".");if len(p)!=3{return false};for _,x:=range p{if x==""||(len(x)>1&&x[0]=='0'){return false};if _,e:=strconv.ParseUint(x,10,64);e!=nil{return false}};return true}
func validate(t string,d capability.Definition)error{if strings.TrimSpace(t)==""||strings.TrimSpace(d.ID)==""||strings.TrimSpace(d.Name)==""||!validVersion(d.Version){return fmt.Errorf("%w: tenant, id, name and semantic version are required",ErrInvalid)};if d.Type!=""&&d.Type!=capability.TypeAtomic&&d.Type!=capability.TypeComposite{return fmt.Errorf("%w: unsupported capability type",ErrInvalid)};return nil}
func versionLess(a,b string)bool{var x,y [3]uint64;for i,p:=range strings.Split(a,"."){x[i],_=strconv.ParseUint(p,10,64)};for i,p:=range strings.Split(b,"."){y[i],_=strconv.ParseUint(p,10,64)};for i:=0;i<3;i++{if x[i]!=y[i]{return x[i]<y[i]}};return false}
func(s *FileStore)persist(n map[string]Record)error{if e:=os.MkdirAll(filepath.Dir(s.path),0700);e!=nil{return e};b,e:=json.MarshalIndent(n,"","  ");if e!=nil{return e};f,e:=os.CreateTemp(filepath.Dir(s.path),".capabilities-*.tmp");if e!=nil{return e};name:=f.Name();defer os.Remove(name);if e=f.Chmod(0600);e==nil{_,e=f.Write(b)};if e==nil{e=f.Sync()};ce:=f.Close();if e==nil{e=ce};if e!=nil{return e};return os.Rename(name,s.path)}
func(s *FileStore)Register(t string,d capability.Definition)(Record,error){if e:=validate(t,d);e!=nil{return Record{},e};r:=Record{TenantID:t,Definition:d};k:=recordKey(t,d.ID,d.Version);s.mu.Lock();defer s.mu.Unlock();if _,ok:=s.records[k];ok{return Record{},ErrConflict};n:=make(map[string]Record,len(s.records)+1);for x,v:=range s.records{n[x]=v};n[k]=r;if e:=s.persist(n);e!=nil{return Record{},e};s.records=n;return r,nil}
func(s *FileStore)Get(t,id,v string)(Record,error){s.mu.RLock();defer s.mu.RUnlock();r,ok:=s.records[recordKey(t,id,v)];if !ok{return Record{},ErrNotFound};return r,nil}
func(s *FileStore)List(t,id string)([]Record,error){s.mu.RLock();defer s.mu.RUnlock();o:=[]Record{};for _,r:=range s.records{if r.TenantID==t&&(id==""||r.Definition.ID==id){o=append(o,r)}};sort.Slice(o,func(i,j int)bool{a,b:=o[i].Definition,o[j].Definition;if a.ID!=b.ID{return a.ID<b.ID};return versionLess(a.Version,b.Version)});return o,nil}
