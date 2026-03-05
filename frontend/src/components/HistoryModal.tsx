import React, { useEffect, useState } from 'react';
import { Modal, List, Button, Spin, Typography } from 'antd';
import { HistoryOutlined, CloseOutlined } from '@ant-design/icons';
import { useSectionHistory } from '../hooks/useSection';
import { useStore } from '../context/StoreContext';
import { SectionHistory } from '../api/sections';
import HistoryContent from './HistoryContent';
import "./HistoryModal.css";

const { Text } = Typography;

type ViewMode = 'initial' | 'user' | 'final';
type DiffMode = 'initialToUser' | 'initialToFinal';

interface HistoryModalProps {
  visible: boolean;
  onClose: () => void;
  onUse: (item: SectionHistory) => void;
  sectionID: string;
}

const HistoryModal: React.FC<HistoryModalProps> = ({ visible, onClose, onUse, sectionID }) => {
  const { state } = useStore();
  const { loadHistory, loadingHistory, historyError } = useSectionHistory(sectionID, false);
  const [selectedItem, setSelectedItem] = useState<SectionHistory | null>(null);
  const [_viewMode, setViewMode] = useState<ViewMode>('final');
  const [showDiff, setShowDiff] = useState<boolean>(false);
  const [_diffMode, setDiffMode] = useState<DiffMode>('initialToFinal');

  useEffect(() => {
    if (visible) {
      loadHistory();
      setSelectedItem(null);
      setShowDiff(false);
      setDiffMode('initialToFinal');
    }
  }, [visible]);

  const items: SectionHistory[] = (state.sectionHistory as any)[sectionID] || [];

  useEffect(() => {
    if (items.length > 0) {
      setSelectedItem(items[0]);
    }
  }, [items]);

  useEffect(() => {
    if (!selectedItem) return;
    setViewMode('final');
    setShowDiff(false);
  }, [selectedItem]);

  useEffect(() => {
    setViewMode('final');
    setDiffMode('initialToFinal');
  }, [showDiff]);

  const latestDate = React.useMemo(() => {
    if (!items.length) return null;
    return Math.max(...items.map(it => new Date(it.section_data.date_modified).getTime()));
  }, [items]);

  const isLatestSelected = selectedItem
    && new Date(selectedItem.section_data.date_modified).getTime() === latestDate;



  const header = (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      <div style={{ display: 'flex', alignItems: 'center' }}>
        <HistoryOutlined style={{ fontSize: 18, marginRight: 8 }} />
        <Text strong>Previous Version</Text>
      </div>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
      <Button
        type="primary"
        disabled={!selectedItem || Boolean(isLatestSelected)}
        onClick={() => {
          if (!selectedItem) return;
          onUse(selectedItem);
        }}
      >
        {Boolean(isLatestSelected) ? 'Currently Used' : 'Use this'}
      </Button>
        <Button type="text" shape="circle" icon={<CloseOutlined />} onClick={onClose} />
      </div>
    </div>
  );

  return (
    <Modal
      title={header}
      visible={visible}
      footer={null}
      width="90vw"
      bodyStyle={{ padding: 0, height: '90vh' }}
      style={{ top: 20 }}
      closable={false}
    >
      {loadingHistory ? (
        <div style={{ textAlign: 'center', padding: 20 }}><Spin size="large" /></div>
      ) : historyError ? (
        <Text type="danger" style={{ padding: 16, display: 'block' }}>
          Error loading history: {historyError}
        </Text>
      ) : (
        <div style={{ display: 'flex', height: '100%' }}>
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
                    <Text>{new Date(item.section_data.date_modified).toLocaleString()}</Text>
                  </List.Item>
                );
              }}
              locale={{ emptyText: 'No history available' }}
            />
          </div>
          <div className='historyContent' style={{ flex: 1, overflow:'auto', padding: 16 }}>
          {selectedItem?.indirect_update_obj && (
            <>
              <h2>Indirect History Update</h2>
              <HistoryContent
                sectionID={selectedItem.indirect_update_obj.section_id}
                selectedItem={selectedItem.indirect_update_obj}
              />
              <h2>Below content was updated while applying changes to above section</h2>

              </>
            )}
          <HistoryContent
            sectionID={sectionID}
            selectedItem={selectedItem}
          />

          </div>
        </div>
      )}
    </Modal>
  );
};

export default HistoryModal;
