package evolution

import (
	"context"
	"fmt"
	"math/rand"
	"strconv"
	"time"

	"agentman/runtime/go/core/capability"
	"agentman/runtime/go/core/experience"
)

type Factory interface {
	FromParent(context.Context, capability.Definition, capability.Genome, []experience.Lesson, string, uint64) (capability.Capability, error)
}

type Candidate struct {
	Capability capability.Capability
	Fitness    float64
	Experience []experience.Record
}

type Result struct {
	Capability capability.Capability
	Parent     string
	Generation uint64
	Lessons    []experience.Lesson
}

type Engine struct {
	Random *rand.Rand
}

func New(seed int64) *Engine {
	if seed == 0 {
		seed = time.Now().UnixNano()
	}
	return &Engine{Random: rand.New(rand.NewSource(seed))}
}

// Evolve performs selection, crossover and mutation over capability genomes.
// The executable implementation is produced by Factory, so evolution changes
// capability behavior while leaving the runtime and model provider untouched.
func (e *Engine) Evolve(ctx context.Context, population []Candidate, f Factory, lessons []experience.Lesson) (Result, error) {
	if len(population) == 0 {
		return Result{}, fmt.Errorf("population is empty")
	}
	if f == nil {
		return Result{}, fmt.Errorf("capability factory is required")
	}
	parent := selectBest(population)
	g := cloneGenome(parent.Capability.Definition().Genome)
	if len(population) > 1 {
		mate := selectBest(population[1:])
		g = crossover(g, mate.Capability.Definition().Genome, e.Random)
	}
	mutate(g, e.Random)
	d := parent.Capability.Definition()
	generation := d.Generation + 1
	version := nextVersion(d.Version, generation)
	child, err := f.FromParent(ctx, d, g, lessons, version, generation)
	if err != nil {
		return Result{}, err
	}
	cd := child.Definition()
	cd.Version = version
	cd.Generation = generation
	cd.Lineage.ParentVersion = d.Version
	cd.Lineage.Ancestors = append([]string{d.Version}, d.Lineage.Ancestors...)
	// Factories may return a concrete implementation whose definition is
	// immutable. Evolution therefore requires the factory to materialize the
	// final definition from the supplied genome.
	_ = cd
	return Result{Capability: child, Parent: d.Version, Generation: generation, Lessons: lessons}, nil
}

func selectBest(c []Candidate) Candidate {
	best := c[0]
	for _, x := range c[1:] {
		if x.Fitness > best.Fitness {
			best = x
		}
	}
	return best
}

func cloneGenome(g capability.Genome) capability.Genome {
	out := make(capability.Genome, len(g))
	for i, x := range g {
		out[i] = x
		out[i].AllowedValues = append([]any(nil), x.AllowedValues...)
	}
	return out
}

func crossover(a, b capability.Genome, r *rand.Rand) capability.Genome {
	out := cloneGenome(a)
	for i := range out {
		for _, bg := range b {
			if bg.Name == out[i].Name && r.Intn(2) == 0 {
				out[i].Value = bg.Value
			}
		}
	}
	return out
}

func mutate(g capability.Genome, r *rand.Rand) {
	for i := range g {
		if !g[i].Mutable || len(g[i].AllowedValues) == 0 || r.Intn(100) >= 25 {
			continue
		}
		g[i].Value = g[i].AllowedValues[r.Intn(len(g[i].AllowedValues))]
	}
}

func nextVersion(v string, generation uint64) string {
	if v == "" {
		return "1.0." + strconv.FormatUint(generation, 10)
	}
	return "1.0." + strconv.FormatUint(generation, 10)
}
