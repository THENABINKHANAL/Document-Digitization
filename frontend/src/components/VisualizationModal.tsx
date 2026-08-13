import React, { useEffect, useState, useRef } from 'react';
import { Modal, List, Button, Spin, Typography } from 'antd';
import { CloseOutlined } from '@ant-design/icons';
import { fetchVisualizations } from '../api/vis';

const { Text } = Typography;

interface VisLoadData {
  aboveText?: string;
  tableHtml?: string;
  belowText?: string;
}

interface VisualizationItem {
  date_modified: string;
  content: string;
}

interface VisualizationModalProps {
  visible: boolean;
  visLoadData: VisLoadData;
  onClose: () => void;
}

const VisualizationModal: React.FC<VisualizationModalProps> = ({
  visible,
  visLoadData,
  onClose,
}) => {
  const [items, setItems] = useState<VisualizationItem[]>([]);
  const [selectedItem, setSelectedItem] = useState<VisualizationItem | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // ref for the right-hand panel container
  const rightPanelRef = useRef<HTMLDivElement>(null);

  // Fetch visualizations when modal opens
  useEffect(() => {
    if (!visible) return;

    setLoading(true);
    setError(null);
    setItems([]);
    setSelectedItem(null);

    (async () => {
      try {
        const data = await fetchVisualizations(
          (visLoadData as any).aboveText,
          (visLoadData as any).tableHtml,
          (visLoadData as any).belowText
        );
        setItems((data as any).visualizations);
      } catch (e: any) {
        setError(e.message || 'Unknown error');
      } finally {
        setLoading(false);
      }
    })();
  }, [visible, visLoadData]);

  // auto-select the first item
  useEffect(() => {
    if (items.length > 0) {
      setSelectedItem(items[0]);
    }
  }, [items]);

  // whenever selectedItem changes, re-run its inline script tag
  useEffect(() => {
    if (!rightPanelRef.current) return;
    const panel = rightPanelRef.current;
    const scripts = Array.from(panel.querySelectorAll('script'));
    scripts.forEach(oldScript => {
      const parent = oldScript.parentElement!;
      // Clone its contents into a fresh <script> so it re-executes
      const newScript = document.createElement('script');
      newScript.type = 'text/javascript';
      newScript.innerHTML = oldScript.innerHTML;

      // Replace the old with the new
      parent.replaceChild(newScript, oldScript);
    });
  }, [selectedItem]);

  const header = (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      <Text strong>Visualizations</Text>
      <Button type="text" shape="circle" icon={<CloseOutlined />} onClick={onClose} />
    </div>
  );

  return (
    <Modal
      title={header}
      visible={visible}       // or `open={visible}` if you're on antd v5+
      footer={null}
      width="80vw"
      bodyStyle={{ padding: 0, height: '70vh' }}
      style={{ top: 20 }}
      closable={false}
    >
      {loading ? (
        <div style={{ textAlign: 'center', padding: 20 }}>
          <Spin size="large" />
        </div>
      ) : error ? (
        <Text type="danger" style={{ padding: 16, display: 'block' }}>
          Error loading visualizations: {error}
        </Text>
      ) : (
        <div style={{ display: 'flex', height: '100%' }}>
          {/* Left pane */}
          <div style={{ width: 300, overflowY: 'auto', borderRight: '1px solid #f0f0f0' }}>
            <List
              dataSource={items}
              renderItem={(item, idx) => {
                const isSelected = selectedItem === item;
                return (
                  <List.Item
                    key={idx}
                    style={{
                      cursor: 'pointer',
                      background: isSelected ? '#e6f7ff' : undefined,
                      padding: '12px 16px',
                    }}
                    onClick={() => setSelectedItem(item)}
                  >
                    <Text>Visualization {idx + 1}</Text>
                  </List.Item>
                );
              }}
              locale={{ emptyText: 'No visualizations available' }}
              bordered={false}
            />
          </div>

          {/* Right pane */}
          <div
            style={{ flex: 1, padding: 16, overflowY: 'auto', whiteSpace: 'pre-wrap' }}
            ref={rightPanelRef}
          >
            {selectedItem ? (
              <div dangerouslySetInnerHTML={{ __html: selectedItem.content }} />
            ) : (
              <Text type="secondary">Select an entry to preview its content.</Text>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
};

export default VisualizationModal;
