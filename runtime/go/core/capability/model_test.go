package capability

import "testing"

func TestGenomeIsPartOfVersionedDefinition(t *testing.T) {
	d := Definition{ID: "x", Version: "1.0.0", Generation: 2, Lineage: Lineage{ParentVersion: "1.0.1"}, Genome: Genome{{Name: "strategy", Value: "verify", Mutable: true}}}
	if d.Genome[0].Value != "verify" || d.Lineage.ParentVersion == "" {
		t.Fatal("invalid capability lineage/genome")
	}
}
