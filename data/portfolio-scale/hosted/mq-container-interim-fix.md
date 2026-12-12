# Apply an IBM MQ interim fix at image build time

An IBM MQ interim fix updates the MQ software for a specific support issue. To include a supported interim fix in a custom MQ container image, apply it in the Dockerfile during the image build. Use the instructions supplied with the specific fix and rebuild the image so replacement containers also carry it.
