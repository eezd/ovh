package updater

import (
	"testing"
	"testing/fstest"
)

// 容器检测错了后果是双向的：
// 漏判 → 容器里给出一个点了必然失败（或者"成功"之后版本回滚）的更新按钮；
// 误判 → 裸机用户的自更新被无故停掉。
func TestInContainerEnvFlag(t *testing.T) {
	cases := map[string]bool{
		"1":       true,
		"true":    true,
		"yes":     true,
		"0":       false,
		"false":   false,
		"FALSE":   false,
		"":        false, // 空 = 交给别的判据
		" false ": false,
	}
	for v, want := range cases {
		got := inContainer(v, fstest.MapFS{})
		if got != want {
			t.Errorf("OVH_IN_CONTAINER=%q、无容器标记时 got %v, want %v", v, got, want)
		}
	}
	t.Setenv("OVH_IN_CONTAINER", "true")
	if !InContainer() {
		t.Fatal("公开入口必须遵循容器环境标记")
	}
}

func TestInContainerFilesystemSignals(t *testing.T) {
	cases := []struct {
		name       string
		filesystem fstest.MapFS
		want       bool
	}{
		{"bare", fstest.MapFS{}, false},
		{"docker", fstest.MapFS{".dockerenv": &fstest.MapFile{}}, true},
		{"podman", fstest.MapFS{"run/.containerenv": &fstest.MapFile{}}, true},
		{"docker-cgroup", fstest.MapFS{"proc/1/cgroup": &fstest.MapFile{Data: []byte("12:memory:/docker/123")}}, true},
		{"containerd-cgroup", fstest.MapFS{"proc/1/cgroup": &fstest.MapFile{Data: []byte("0::/containerd/123")}}, true},
		{"kubernetes-cgroup", fstest.MapFS{"proc/1/cgroup": &fstest.MapFile{Data: []byte("0::/kubepods/123")}}, true},
		{"lxc-cgroup", fstest.MapFS{"proc/1/cgroup": &fstest.MapFile{Data: []byte("0::/lxc/123")}}, true},
		{"host-cgroup", fstest.MapFS{"proc/1/cgroup": &fstest.MapFile{Data: []byte("0::/user.slice")}}, false},
	}
	for _, tc := range cases {
		for _, flag := range []string{"", "0", "false", "FALSE"} {
			t.Run(tc.name+"/flag="+flag, func(t *testing.T) {
				if got := inContainer(flag, tc.filesystem); got != tc.want {
					t.Errorf("容器文件系统检测 got %v, want %v", got, tc.want)
				}
			})
		}
	}
}

// 更新指引必须把"为什么"说清楚，否则用户只会觉得功能坏了。
func TestContainerUpdateHintIsActionable(t *testing.T) {
	for _, must := range []string{"docker compose pull", "docker pull", "git.134333.xyz/eezd/ovh:latest", "卷", "可写层"} {
		if !contains(ContainerUpdateHint, must) {
			t.Errorf("更新指引里缺少 %q", must)
		}
	}
}

func contains(h, n string) bool {
	for i := 0; i+len(n) <= len(h); i++ {
		if h[i:i+len(n)] == n {
			return true
		}
	}
	return false
}
