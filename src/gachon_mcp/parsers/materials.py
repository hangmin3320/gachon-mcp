"""강의자료 파서 (담당: materials 워커).

담당 페이지:
- `/mod/ubfile/view.php?id={cmid}` → `/local/ubdoc/` 뷰어 (다운로드 허용 여부 판단)
- `/mod/folder/view.php?id={cmid}` 폴더 파일 트리
- 원본 다운로드: `/local/ubdoc/download.php?id={cmid}&tp=m&pg=ubfile`,
  `/pluginfile.php/{contextId}/mod_folder/content/0/{파일명}?forcedownload=1`
"""
