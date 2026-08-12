import { API_BASE_URL } from '../config';

export interface TranscribeSessionConfig {
  url: string;
  region: string;
  languageCode: string;
  sampleRate: number;
  mediaEncoding: string;
}

export const fetchTranscribeSession = async (): Promise<TranscribeSessionConfig> => {
  const response = await fetch(`${API_BASE_URL}/transcribe/presign`);
  if (!response.ok) {
    throw new Error(`Failed to create Transcribe session. Status: ${response.status}`);
  }

  return response.json();
};
