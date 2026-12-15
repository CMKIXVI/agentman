package company

import ("crypto/rand"; "encoding/hex"; "strings"; "time")

type roleTemplate struct { name, role, kind string; capabilities []string; children []roleTemplate }
func leaf(name,role string,caps ...string) roleTemplate { return roleTemplate{name:name,role:role,kind:"sub_agent",capabilities:caps} }
func departmentTemplates(name string) []roleTemplate {
 switch normalize(name) {
 case "sales": return []roleTemplate{{name:"Sales Lead",role:"department_lead",kind:"department",capabilities:[]string{"sales.pipeline.read","sales.pipeline.manage","sales.forecast"},children:[]roleTemplate{{name:"Lead Researcher",role:"lead_research",kind:"sub_agent",capabilities:[]string{"sales.lead.research"},children:[]roleTemplate{{name:"Company Enricher",role:"company_enrichment",kind:"atomic",capabilities:[]string{"web.research"}}}},leaf("Account Executive","account_executive","sales.opportunity.manage","sales.email.draft")}}}
 case "human resources": return []roleTemplate{{name:"People Lead",role:"department_lead",kind:"department",capabilities:[]string{"hr.people.read","hr.people.manage","hr.policy.answer"},children:[]roleTemplate{leaf("Talent Partner","talent_partner","hr.candidate.screen","hr.interview.coordinate"),leaf("People Operations","people_operations","hr.onboarding","hr.leave.manage")}}}
 case "project management": return []roleTemplate{{name:"Project Lead",role:"department_lead",kind:"department",capabilities:[]string{"projects.read","projects.manage","projects.risk.review"},children:[]roleTemplate{leaf("Project Planner","project_planner","projects.plan","projects.schedule"),leaf("Delivery Analyst","delivery_analyst","projects.status.report","projects.risk.detect")}}}
 case "finance": return []roleTemplate{{name:"Finance Lead",role:"department_lead",kind:"department",capabilities:[]string{"finance.ledger.read","finance.forecast"},children:[]roleTemplate{leaf("Accounts Analyst","accounts_analyst","finance.invoice.review","finance.reconcile")}}}
 case "customer support": return []roleTemplate{{name:"Support Lead",role:"department_lead",kind:"department",capabilities:[]string{"support.queue.read","support.quality.review"},children:[]roleTemplate{leaf("Support Specialist","support_specialist","support.ticket.classify","support.reply.draft")}}}
 default: return []roleTemplate{{name:strings.TrimSpace(name)+" Lead",role:"department_lead",kind:"department",capabilities:[]string{"tasks.create","tasks.read","tasks.update"},children:[]roleTemplate{leaf(strings.TrimSpace(name)+" Coordinator","department_coordinator","tasks.coordinate")}}}
 }
}
func newID() string { b:=make([]byte,16); if _,err:=rand.Read(b); err!=nil { panic(err) }; return hex.EncodeToString(b) }
func Build(in CreateInput,now time.Time) Company {
 c:=Company{ID:newID(),TenantID:strings.TrimSpace(in.TenantID),Name:strings.TrimSpace(in.Name),Slug:in.Slug,Industry:strings.TrimSpace(in.Industry),CreatedAt:now.UTC(),UpdatedAt:now.UTC(),Departments:[]Department{},Agents:[]Agent{}}
 for _,raw:=range in.Departments { name:=strings.TrimSpace(raw); d:=Department{ID:newID(),Name:name,Slug:strings.ReplaceAll(normalize(name)," ","-")}; c.Departments=append(c.Departments,d); for _,t:=range departmentTemplates(name) { addAgent(&c,d.ID,"",t) } }
 return c
}
func addAgent(c *Company,deptID,parent string,t roleTemplate) { a:=Agent{ID:newID(),DepartmentID:deptID,Name:t.name,Role:t.role,Kind:t.kind,ParentID:parent,Capabilities:append([]string{},t.capabilities...),Status:"draft",Version:1}; c.Agents=append(c.Agents,a); for _,child:=range t.children { addAgent(c,deptID,a.ID,child) } }
