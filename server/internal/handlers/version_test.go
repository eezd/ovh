package handlers

import "testing"

func TestVersionNewer(t *testing.T) {
	cases := []struct {
		latest  string
		current string
		want    bool
	}{
		{"20261122-aaaaaaaa", "20261122-aaaaaaaa", false},
		{"20261122-11111111", "20261122-ffffffff", true},
		{"20261123-aaaaaaaa", "20261122-ffffffff", true},
		{"20261121-ffffffff", "20261122-aaaaaaaa", false},
		{"20261122-aaaaaaaa", "v0.1.32", true},
		{"v0.1.33", "20261122-aaaaaaaa", false},
		{"v0.1.33", "v0.1.32", true},
		{"v0.1.32", "v0.1.33", false},
		{"20261122-aaaaaaaa", "dev", false},
		{"20260230-aaaaaaaa", "v0.1.32", false},
		{"v20261122-aaaaaaaa", "v20261122-bbbbbbbb", true},
	}
	for _, tc := range cases {
		t.Run(tc.latest+"_from_"+tc.current, func(t *testing.T) {
			if got := versionNewer(tc.latest, tc.current); got != tc.want {
				t.Fatalf("versionNewer(%q, %q) = %v, want %v", tc.latest, tc.current, got, tc.want)
			}
		})
	}
}
