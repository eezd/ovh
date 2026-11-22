package handlers

import (
	"encoding/json"
	"io"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/gin-gonic/gin"

	"github.com/ovh-buy/server/internal/app"
	"github.com/ovh-buy/server/internal/updater"
)

// Version 当前二进制版本，由发布构建用 ldflags 注入 YYYYMMDD-xxxxxxxx。
// 默认 "dev" 给 go run / 未注入的 build。
var Version = "dev"

// GetVersion GET /api/version  无需鉴权,前端启动时拿来显示
func GetVersion(state *app.State) gin.HandlerFunc {
	return func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{
			"version": Version,
		})
	}
}

// 上游仓库与更新源都在 internal/updater 里定义(updater.Repo / updater.LatestReleaseURL),
// 这里不再另存一份 —— 两处各写一份的话,换源时漏改一边就会出现"检查到的版本"和
// "实际装上的版本"不是同一个的诡异现象。
const updateUserAgent = "OVH-Console-UpdateChecker"

// remoteRelease 只挑要用的字段反序列化。
type remoteRelease struct {
	TagName     string `json:"tag_name"`
	Name        string `json:"name"`
	HTMLURL     string `json:"html_url"`
	PublishedAt string `json:"published_at"`
	Body        string `json:"body"`
	Prerelease  bool   `json:"prerelease"`
	Draft       bool   `json:"draft"`
}

// trimV 去掉 tag 的 v 前缀
func trimV(s string) string { return strings.TrimPrefix(strings.TrimSpace(s), "v") }

// parseSemver 把 "v0.0.2" / "0.1.10" 切成 [0 0 2] / [0 1 10],
// 解析失败的段当 0,简单稳定的字典序比较够用
func parseSemver(s string) [3]int {
	s = strings.TrimSpace(s)
	s = strings.TrimPrefix(s, "v")
	s = strings.TrimPrefix(s, "V")
	if i := strings.IndexAny(s, "-+"); i >= 0 {
		s = s[:i]
	}
	parts := strings.SplitN(s, ".", 3)
	var v [3]int
	for i := 0; i < 3 && i < len(parts); i++ {
		n, _ := strconv.Atoi(parts[i])
		v[i] = n
	}
	return v
}

var releaseVersionPattern = regexp.MustCompile(`^[0-9]{8}-[0-9a-f]{8}$`)

// versionNewer 支持日期 + SHA，并保留旧三段式版本迁移。
// 同日的哈希没有大小关系；由更新源的 latest 选择结果决定更新目标。
func versionNewer(latest, current string) bool {
	latest, current = trimV(latest), trimV(current)
	if latest == current || current == "dev" {
		return false
	}
	if releaseVersionPattern.MatchString(latest) {
		if _, err := time.Parse("20060102", latest[:8]); err != nil {
			return false
		}
		if releaseVersionPattern.MatchString(current) {
			return latest[:8] >= current[:8]
		}
		return true
	}
	if releaseVersionPattern.MatchString(current) {
		return false
	}
	l := parseSemver(latest)
	c := parseSemver(current)
	for i := 0; i < 3; i++ {
		if l[i] > c[i] {
			return true
		}
		if l[i] < c[i] {
			return false
		}
	}
	return false
}

// CheckUpdate GET /api/version/check-update
// 收到请求后从 Forgejo 查询最新 Release，再与本地 Version 比较。
// 后端不缓存、不定时跑、不存任何状态,纯粹被动响应:每次访问触发一次拉取。
// 频率控制全交给前端 React Query 的 staleTime(同一会话 1h 内不重复请求)。
// dev 版本(未注入 ldflags)也返回 latest 信息,但 hasUpdate 始终 false,避免开发时刷屏。
func CheckUpdate(state *app.State) gin.HandlerFunc {
	return func(c *gin.Context) {
		// 与实际更新使用相同的来源，并保留 OVH_UPDATE_API 的显式覆盖。
		url := updater.LatestReleaseURL()
		client := &http.Client{Timeout: 15 * time.Second}
		req, err := http.NewRequestWithContext(c.Request.Context(), http.MethodGet, url, nil)
		if err != nil {
			c.JSON(http.StatusBadGateway, gin.H{"error": "更新源地址无效: " + err.Error(), "current": Version})
			return
		}
		req.Header.Set("Accept", "application/json")
		req.Header.Set("User-Agent", updateUserAgent)

		resp, err := client.Do(req)
		if err != nil {
			state.Logger.Warn("update check 拉取失败: "+err.Error(), "version")
			c.JSON(http.StatusBadGateway, gin.H{"error": err.Error(), "current": Version})
			return
		}
		defer resp.Body.Close()

		const maxReleaseResponse = 2 << 20
		body, err := io.ReadAll(io.LimitReader(resp.Body, maxReleaseResponse+1))
		if err != nil {
			c.JSON(http.StatusBadGateway, gin.H{"error": err.Error(), "current": Version})
			return
		}
		if len(body) > maxReleaseResponse {
			c.JSON(http.StatusBadGateway, gin.H{"error": "更新源响应过大,已中止读取", "current": Version})
			return
		}
		if resp.StatusCode != http.StatusOK {
			c.JSON(resp.StatusCode, gin.H{
				"error":   "upstream returned " + strconv.Itoa(resp.StatusCode),
				"detail":  strings.TrimSpace(string(body)),
				"current": Version,
			})
			return
		}

		var rel remoteRelease
		if err := json.Unmarshal(body, &rel); err != nil {
			c.JSON(http.StatusBadGateway, gin.H{"error": err.Error(), "current": Version})
			return
		}

		latest := strings.TrimPrefix(rel.TagName, "v")
		hasUpdate := Version != "dev" && versionNewer(latest, Version)

		c.JSON(http.StatusOK, gin.H{
			"current":     Version,
			"latest":      latest,
			"tag":         rel.TagName,
			"name":        rel.Name,
			"hasUpdate":   hasUpdate,
			"url":         rel.HTMLURL,
			"publishedAt": rel.PublishedAt,
			"body":        rel.Body,
			"prerelease":  rel.Prerelease,
			"checkedAt":   time.Now().UTC().Format(time.RFC3339),
			// 容器里自更新是停用的 —— 界面据此把"立即更新"换成"怎么拉新镜像",
			// 而不是给一个点了必然失败的按钮。
			"inContainer": updater.InContainer(),
			"updateHint":  containerHintIfNeeded(),
		})
	}
}

// containerHintIfNeeded 容器里返回更新指引,否则空串。
func containerHintIfNeeded() string {
	if updater.InContainer() {
		return updater.ContainerUpdateHint
	}
	return ""
}
