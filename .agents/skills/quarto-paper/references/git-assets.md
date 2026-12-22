# 共享素材的 Git LFS 配置

Markdown、项目配置和文献索引用普通 Git。团队共享的 DOCX 构建素材一律走 Git LFS，不设大小门槛。将 PNG、JPEG、SVG 等原图、Word 参考模板、视频或其他必需二进制素材放到 `assets/lfs/`。目录不是权限控制：私有素材、本地试验稿、缓存和不共享的交付产物应放在受控目录，并由 `.gitignore` 排除，不进入 Git 或 LFS。

## 新项目配置

先安装 Git LFS，进入自己的文档项目根目录运行 `git lfs install --local`。将下列一行加入项目根目录的 `.gitattributes`，并和源稿一起提交。只把批准共享的构建素材放进此目录，不按扩展名扫整个仓库。已有目录也可以用等价的路径规则覆盖；不要为套示例而移动既有文件或改坏引用。

```gitattributes
assets/lfs/** filter=lfs diff=lfs merge=lfs -text
```

例如，将 `assets/lfs/现场原图.png` 和 `assets/lfs/reference.docx` 加入 Git 后，运行 `git lfs ls-files` 确认两者在清单中，`git check-attr filter -- assets/lfs/reference.docx` 应返回 `filter: lfs`。若 Word 模板在这个目录，Quarto 的 `format.docx.reference-doc` 应指向此文件。团队成员拉取后用 `git lfs pull` 下载实际素材；构建前如果文件仍然只是 LFS 指针，先补齐文件再渲染。

本规则适用于团队文档项目；它不追溯迁移本工具仓库已经提交的合成样例。普通 Git 和 LFS 都不负责授予再分发许可。不要为了启用新规则而擅自重写已有 Git 历史；已有项目需要迁移时单独评估。详见 [GitHub 的 Git LFS 配置说明](https://docs.github.com/en/repositories/working-with-files/managing-large-files/configuring-git-large-file-storage?platform=windows)。
