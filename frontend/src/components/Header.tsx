import React, { useMemo, useState } from 'react';
import { useStore } from '../context/StoreContext';
import { Segmented, Dropdown, Button, Checkbox, Divider, Space, Typography, Tooltip, message } from 'antd';
import { DownOutlined, DownloadOutlined } from '@ant-design/icons';
import "./Header.css";

interface HeaderProps {}

const Header: React.FC<HeaderProps> = () => {
  const { state, dispatch } = useStore();
  const { headerTitle, viewedDataType } = state;

  // This segmented control is unrelated to download; keeping your existing UI.
  const options = [
    { label: 'html', value: 'html' },
    { label: 'xml', value: 'xml' },
    { label: 'md', value: 'markdown' },
  ];

  const handleChange = (value: string) => {
    dispatch({ type: 'SET_VIEWED_DATA_TYPE', payload: value });
  };

  return (
    <header style={headerStyle}>
      <div />
      <h1 style={titleStyle}>{headerTitle}</h1>
      <div style={{ display: 'flex' }}>
        <Download />
        <Segmented<string>
          value={viewedDataType}
          style={{ marginLeft: '5px' }}
          onChange={handleChange}
          options={options}
        />
      </div>
    </header>
  );
};

const Download: React.FC = () => {
  const { state } = useStore();
  const { images: imageList = [], extractedData, headerTitle } = state as any;

  // Pages are the actual page numbers. Label must be the raw int.
  type PageItem = { key: string; label: number };
  const pages: PageItem[] = useMemo(
    () =>
      (imageList as any[]).map((img, i) => {
        // Try to show human page number if present; otherwise fallback to index
        const n =
          typeof img?.image_number === 'number'
            ? img.image_number
            : i; // your sample shows image_number starting at 0
        return { key: String(n), label: n };
      }),
    [imageList]
  );

  const [open, setOpen] = useState(false);
  const [checkedKeys, setCheckedKeys] = useState<string[]>([]);
  const [format, setFormat] = useState<'html' | 'csv'>('html'); // no markdown
  const [merge, setMerge] = useState<boolean>(true);
  const [downloading, setDownloading] = useState(false);

  const allKeys = pages.map((p) => p.key);
  const allChecked = checkedKeys.length > 0 && checkedKeys.length === allKeys.length;
  const indeterminate = checkedKeys.length > 0 && checkedKeys.length < allKeys.length;

  const toggleAll = (checked: boolean) => setCheckedKeys(checked ? allKeys : []);
  const onToggleSingle = (key: string, checked: boolean) =>
    setCheckedKeys((prev) => (checked ? Array.from(new Set([...prev, key])) : prev.filter((k) => k !== key)));

  //const close = () => setOpen(false);

  // ---- Helpers ----
  const saveBlob = (filename: string, blob: Blob) => {
    // Use FileSaver for cross-browser
    import('file-saver').then(({ saveAs }) => saveAs(blob, filename));
  };

  const getSectionIdsForPage = (pageKey: string) => {
    // pageKey corresponds to image.image_number (as string)
    const img = (imageList as any[]).find(
      (im) => String(typeof im?.image_number === 'number' ? im.image_number : '') === pageKey
    );
    const sectionIds: string[] = Array.isArray(img?.sections) ? img.sections.map((s: any) => s.id) : [];
    return sectionIds;
  };

  const getHtmlSectionsForPage = (pageKey: string) => {
    const sectionIds = new Set(getSectionIdsForPage(pageKey));
    // extractedData.html is an array of { data, id, type, sectionDataId }
    const htmlSections = Array.isArray(extractedData?.html)
      ? extractedData.html.filter((s: any) => sectionIds.has(s.id))
      : [];
    return htmlSections as Array<{ data: string; id: string; type: string; sectionDataId: string }>;
  };

  const pageHtmlString = (pageKey: string) => {
    const htmlSections = getHtmlSectionsForPage(pageKey);
    if (htmlSections.length === 0) return '';
    // Concatenate sections in the natural page order found in image.sections
    const order = getSectionIdsForPage(pageKey);
    const ordered = htmlSections.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
    return ordered.map((s) => s.data).join('\n');
  };

  // CSV: extract from any <table> elements inside the page HTML.
  const textFromHtml = (html: string) => {
    const div = document.createElement('div');
    div.innerHTML = html;
    return div.textContent || '';
  };

  const escapeCsvCell = (val: string) => {
    const needsQuotes = /[",\n]/.test(val);
    const escaped = val.replace(/"/g, '""');
    return needsQuotes ? `"${escaped}"` : escaped;
  };

  const htmlToCsvForPage = (pageKey: string) => {
    const html = pageHtmlString(pageKey);
    if (!html.trim()) {
      // no html for this page
      return 'page,text\n' + `${pageKey},`;
    }
    const container = document.createElement('div');
    container.innerHTML = html;

    const tables = Array.from(container.querySelectorAll('table'));
    const rowsOut: string[] = [];

    if (tables.length > 0) {
      // Add header with page column
      rowsOut.push('page,' + 'col1');
      // For each table, walk rows
      tables.forEach((tbl) => {
        const rows = Array.from(tbl.querySelectorAll('tr'));
        rows.forEach((tr) => {
          const cells = Array.from(tr.querySelectorAll('th,td')).map((c) =>
            escapeCsvCell((c.textContent || '').trim())
          );
          // If a header row has <th>, keep them as data; consumer can detect
          const line = [pageKey, ...cells].join(',');
          rowsOut.push(line);
        });
      });
      return rowsOut.join('\n');
    } else {
      // No tables: make a single-column CSV with the text content lines
      const text = textFromHtml(html).split('\n').map((s) => s.trim()).filter(Boolean);
      const header = 'page,text';
      const lines = text.map((t) => `${pageKey},${escapeCsvCell(t)}`);
      return [header, ...lines].join('\n');
    }
  };

  const mergedHtml = (pageKeys: string[]) => {
    const parts = pageKeys.map(
      (k) => `<!-- page ${k} start -->\n${pageHtmlString(k)}\n<!-- page ${k} end -->`
    );
    // Minimal wrapper
    return `<!doctype html>
<html><head><meta charset="utf-8"><title>${(headerTitle || 'document') + ' (merged)'}</title></head>
<body>
${parts.join('\n<hr/>\n')}
</body></html>`;
  };

  const mergedCsv = (pageKeys: string[]) => {
    // Merge per-page CSVs, ensuring a single header. We will standardize to "page,..." prefix.
    const chunks = pageKeys.map((k) => htmlToCsvForPage(k));
    // Keep the header from the first chunk, drop headers from the rest if identical
    const out: string[] = [];
    let header: string | null = null;
    chunks.forEach((csv, _) => {
      const lines = csv.split('\n');
      if (lines.length === 0) return;
      const thisHeader = lines[0];
      if (!header) {
        header = thisHeader;
        out.push(thisHeader);
        out.push(...lines.slice(1));
      } else {
        // If header matches, drop it; else keep anyway separated
        if (thisHeader === header) {
          out.push(...lines.slice(1));
        } else {
          // Separate block with its own header
          out.push(...lines);
        }
      }
    });
    return out.join('\n');
  };

  const handleDownload = async () => {
    if (checkedKeys.length === 0) return;
    setDownloading(true);
    try {
      // Sort selected pages numerically for stable order
      const pageKeys = [...checkedKeys].sort((a, b) => Number(a) - Number(b));

      if (merge) {
        if (format === 'html') {
          const html = mergedHtml(pageKeys);
          const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
          saveBlob(`${(headerTitle || 'document').toString().replace(/[^\w.-]+/g, '_')}.html`, blob);
        } else {
          const csv = mergedCsv(pageKeys);
          const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
          saveBlob(`${(headerTitle || 'document').toString().replace(/[^\w.-]+/g, '_')}.csv`, blob);
        }
      } else {
        // Zip multiple files
        const [{ default: JSZip }, { saveAs }] = await Promise.all([
          import('jszip'),
          import('file-saver'),
        ]);
        const zip = new JSZip();

        if (format === 'html') {
          pageKeys.forEach((k) => {
            const html = pageHtmlString(k);
            const content =
              /^\s*</.test(html)
                ? html
                : `<!doctype html><html><head><meta charset="utf-8"></head><body>${html}</body></html>`;
            zip.file(`page${k}.html`, content);
          });
        } else {
          pageKeys.forEach((k) => {
            const csv = htmlToCsvForPage(k);
            zip.file(`page${k}.csv`, csv);
          });
        }

        const blob = await zip.generateAsync({ type: 'blob' });
        saveAs(blob, `${(headerTitle || 'pages').toString().replace(/[^\w.-]+/g, '_')}_${format}.zip`);
      }

      message.success('Download started');
      setOpen(false);
    } catch (e: any) {
      console.error(e);
      message.error(e?.message || 'Failed to prepare download');
    } finally {
      setDownloading(false);
    }
  };

  const overlay = (
    <div style={{ padding: 12, width: 320 }}>
      <Typography.Text strong>Select pages</Typography.Text>
      <div style={{ marginTop: 8, marginBottom: 8 }}>
        <Checkbox
          checked={allChecked}
          indeterminate={indeterminate}
          onChange={(e) => toggleAll(e.target.checked)}
          disabled={!pages.length}
        >
          Select all
        </Checkbox>
      </div>

      <div
        style={{
          border: '1px solid var(--border-color, #f0f0f0)',
          borderRadius: 8,
          maxHeight: 220,
          overflow: 'auto',
          padding: 8,
          background: 'var(--bg-elevated, #fff)',
        }}
      >
        {pages.length === 0 ? (
          <Typography.Text type="secondary">No pages found.</Typography.Text>
        ) : (
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            {pages.map((p) => (
              <Checkbox
                key={p.key}
                checked={checkedKeys.includes(p.key)}
                onChange={(e) => onToggleSingle(p.key, e.target.checked)}
              >
                {p.label}
              </Checkbox>
            ))}
          </Space>
        )}
      </div>

      <Divider style={{ margin: '12px 0' }} />

      <Space direction="vertical" size={10} style={{ width: '100%' }}>
        <div>
          <Typography.Text strong>Download format</Typography.Text>
          <div style={{ marginTop: 8 }}>
            <Segmented<'html' | 'csv'>
              value={format}
              onChange={(val) => setFormat(val)}
              options={[
                { label: 'HTML', value: 'html' },
                { label: 'CSV', value: 'csv' },
              ]}
              disabled={checkedKeys.length === 0}
            />
          </div>
        </div>

        <Tooltip title="If checked, export a single file merging all selected pages. If unchecked, export one file per page in a ZIP.">
          <Checkbox checked={merge} onChange={(e) => setMerge(e.target.checked)} disabled={checkedKeys.length === 0}>
            Merge pages into single file
          </Checkbox>
        </Tooltip>
      </Space>

      <Divider style={{ margin: '12px 0' }} />

      <Space style={{ width: '100%', justifyContent: 'flex-end' }}>
        <Button onClick={() => setOpen(false)} disabled={downloading}>Cancel</Button>
        <Button
          type="primary"
          icon={<DownloadOutlined />}
          disabled={checkedKeys.length === 0 || downloading}
          loading={downloading}
          onClick={handleDownload}
        >
          Download
        </Button>
      </Space>
    </div>
  );

  return (
    <Dropdown
      open={open}
      onOpenChange={setOpen}
      trigger={['click']}
      dropdownRender={() => overlay}
      placement="bottomRight"
      className="downloadDropdown"
      overlayStyle={{ backgroundColor: 'white', borderRadius: '5px', border: '1px solid rgba(51,51,51, 0.2)' }}
    >
      <Button icon={<DownloadOutlined />}>
        Download <DownOutlined />
      </Button>
    </Dropdown>
  );
};

const headerStyle: React.CSSProperties = {
  boxShadow: '0 2px 4px rgba(0,0,0,0.1)',
  borderBottom: '1px solid var(--border-color)',
  padding: '10px',
  display: 'flex',
  gap: 8,
  justifyContent: 'space-between',
  alignItems: 'center',
  minHeight: '50px',
};

const titleStyle: React.CSSProperties = {
  margin: 0,
  fontSize: '20px',
};

export default Header;
