package experience

import "time"

// Record is one observed attempt by a capability. It is the bridge between
// execution and learning: raw experience can be retained, evaluated and then
// converted into lessons or fitness signals.
type Record struct {
	ID                string         `json:"id"`
	CapabilityID      string         `json:"capability_id"`
	CapabilityVersion string         `json:"capability_version"`
	Generation        uint64         `json:"generation"`
	Timestamp         time.Time      `json:"timestamp"`
	Input             any            `json:"input"`
	Output            any            `json:"output"`
	Success           bool           `json:"success"`
	Fitness           float64        `json:"fitness"`
	Error             string         `json:"error,omitempty"`
	Observations      map[string]any `json:"observations,omitempty"`
	Lessons           []Lesson       `json:"lessons,omitempty"`
}

type Lesson struct {
	Statement  string   `json:"statement"`
	Tags       []string `json:"tags,omitempty"`
	Confidence float64  `json:"confidence"`
}
