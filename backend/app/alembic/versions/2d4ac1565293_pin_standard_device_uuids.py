"""pin_standard_device_uuids

Revision ID: 2d4ac1565293
Revises: 3dce59649973
Create Date: 2026-12-16 00:53:37.808497

"""
from __future__ import annotations

from uuid import UUID, uuid5

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "2d4ac1565293"
down_revision = "3dce59649973"
branch_labels = None
depends_on = None

# Dedicated namespace for deriving deterministic UUIDv5 values for built-in devices.
DEVICE_CATALOG_UUID_NAMESPACE = UUID("6f3c8e2a-9b41-4d7c-a5e0-1c8f2b4d9a63")


def generate_catalog_uuid(table_name: str, canonical_name: str) -> UUID:
    """Derive a deterministic UUIDv5 for a built-in device catalog entry."""
    key = f"ecosignal:device_catalog:{table_name.strip().lower()}:{canonical_name.strip().lower()}"
    return uuid5(DEVICE_CATALOG_UUID_NAMESPACE, key)


# Self-contained frozen catalog snapshots: (uuid, legacy_fixed_id, *match_columns)
_PINNED_RECORDERS: tuple[tuple[str, int | None, str, str | None, str | None], ...] = (
    ('17c37602-b082-5c5b-b537-6d297bba3df8', 1, 'µRUDAR-mk2', None, 'Cetacean Research Technology'),
    ('0eb985c2-ab38-5d4a-9950-ee691bf75305', 2, 'AAD Moored Acoustic Recorder', None, None),
    ('2ccdd6ce-946f-5c61-94f7-d1957c1cd6d8', 3, 'Audiomoth 1.0.0', '1.0.0', 'Open Acoustic Devices'),
    ('2c3ea8a9-8cb3-55bd-970c-eb0ecd3ba4cf', 4, 'AudioMoth 1.1.0', '1.1.0', 'Open Acoustic Devices'),
    ('74d733d2-faaa-5596-a0aa-8c15c265bb6b', 5, 'Audiomoth 1.2.0', '1.2.0', 'Open Acoustic Devices'),
    ('3f9ac90b-61a4-5948-8647-764438e39524', 6, 'BAR-LT', None, 'Frontier Labs'),
    ('eb7ff660-8c97-5ace-8ab4-1aed510cf93f', 7, 'COLMEIA', None, 'Laboratoire Géosciences Océan'),
    ('5c6ebe02-52a1-53bb-b778-221032b5b38f', 8, 'Curtin Underwater Sound Recorder', None, None),
    ('703dfda1-a202-5bdf-9d31-821ee1cb314b', 9, 'DR-05', None, 'Tascam'),
    ('da9203ef-e51c-5de3-bc85-e39d5d092722', 10, 'DR-07', None, 'Tascam'),
    ('b0fe203d-a53a-57d6-aa14-b7c3b1168832', 11, 'DR-44WL', None, 'Tascam'),
    ('eccd8b4b-86f5-5cca-8a46-18709c20eab4', 12, 'DS-850', None, 'Olympus'),
    ('2478a6c7-d184-5a0d-a4c1-af4011c253f8', 13, 'DSG-ST', None, 'Loggerhead'),
    ('3b8552e1-4276-59d9-94c7-7f4b278156e1', 14, 'F6', None, 'Zoom'),
    ('c0314461-58bb-5eca-a39b-82cc3e9f38c7', 15, 'H4n', None, 'Zoom'),
    ('b504a95a-7556-5c03-9710-e27534a97f26', 16, 'H5', None, 'Zoom'),
    ('daa0c87d-e73c-5f96-9961-53af424d8bdd', 17, 'HYDROMOMAR', None, 'Laboratoire Géosciences Océan'),
    ('68d57b1e-d275-5f24-8a4b-2125b3057b3c', 18, 'LG L70', None, 'LG'),
    ('05c7f6b7-4d14-53be-bb21-c16d63ff3efb', 19, 'LS-P4', None, 'Olympus'),
    ('a0f5dcba-bf88-5878-baff-d8997ae9ef50', 20, 'Nomad Jukebox', None, 'Creative'),
    ('ee4b31a0-dcda-521b-9a34-e3cce89801c9', 21, 'PMD 661', None, 'Marantz Professional'),
    ('f50b5260-bb8b-5c36-9958-19ea26d96b54', 22, 'PMEL AUH/Haruphone', None, None),
    ('b9cab663-b0bd-53a1-bbae-6353fbfb13b1', 23, 'Recoti recorder', None, None),
    ('fb1f5dba-9ace-56cd-96dd-aa601604aad3', 24, 'SOLO recorder', None, 'Self-built'),
    ('50ecd979-562f-529d-a422-1823f8d2cac6', 25, 'Song Meter Mini', None, 'Wildlife Acoustics'),
    ('b960970b-5896-58ad-bded-98b6fabc7c1d', 26, 'Song Meter SM1', None, 'Wildlife Acoustics'),
    ('29547be1-0470-598a-9bfc-8c6cf48ceb53', 27, 'Song Meter SM2', None, 'Wildlife Acoustics'),
    ('33b15f38-43d6-5bf7-9e7e-9a2f1a8555b9', 28, 'Song Meter SM2+', None, 'Wildlife Acoustics'),
    ('7edc10b9-aeb2-52e9-9976-7a1d32382ad5', 29, 'Song Meter SM2Bat+', None, 'Wildlife Acoustics'),
    ('d73dfd29-3104-52c2-a857-77ecd211c5bb', 30, 'Song Meter SM3', None, 'Wildlife Acoustics'),
    ('28049532-8c9e-56fc-99ff-6eb8243a9dde', 31, 'Song Meter SM3 Bat', None, 'Wildlife Acoustics'),
    ('f1312dab-d9a0-54d9-a38a-7a56b3db6bd2', 32, 'Song Meter SM4', None, 'Wildlife Acoustics'),
    ('40606eed-da48-5cc7-aad4-47c6514ef34e', 33, 'Song Meter SM4 Bat FS', None, 'Wildlife Acoustics'),
    ('75c0cf65-9cfd-5405-962d-eeb0960f9952', 34, 'Soundscape Explorer', None, 'Lunilettronik'),
    ('914ff294-6ee2-5b79-9e28-82a8f30a5c7d', 35, 'SoundTrap ST300 HF', None, 'OceanInstruments'),
    ('622dcd57-1ecd-5925-b8c7-832933357f0e', 36, 'SoundTrap ST300 STD', None, 'OceanInstruments'),
    ('e49bfa1e-2e32-5072-bd74-2d8d9fa8d938', 37, 'SoundTrap ST600 STD', None, 'OceanInstruments'),
    ('c9444741-f2f5-5672-9e49-0fb62845f341', 38, 'SWIFT', None, 'The Cornell lab of Ornithology'),
    ('933e9de0-30cb-55ea-a9dc-518fd3177c3a', 39, 'SwiftOne', None, 'The Cornell lab of Ornithology'),
    ('9c5c6c85-ac36-5e81-8413-4c0fee5a4c5a', None, 'AUSOMS-mini (AQM-102)', None, 'AquaSound'),
    ('30c2316c-72ac-5643-b66c-fb0f34f98fb6', None, 'MARU', None, 'K. Lisa Yang Center for Conservation Bioacoustics'),
    ('4d0999c7-57c9-57dc-adfb-e77a948cd0c2', None, 'none (cabled hydrophone)', None, ''),
    ('4faea99a-7e13-50e9-98fd-a88f08df468b', None, 'DM-620', None, 'Olympus'),
    ('c98d0196-09c2-5d7b-a3ac-e8d71c989201', None, 'FR-2LE', None, 'Fostex'),
    ('2040d9ba-0827-59c5-9620-d770550ff0d9', None, 'PMD 660', None, 'Marantz'),
    ('8c9d6bd3-efc7-5c10-a022-39db672fe6ad', None, 'LS-3', None, 'Olympus'),
    ('e22019f0-3abd-5349-ab66-9251c2cfbb35', None, 'D240x', None, 'Petterson'),
    ('d79d02fa-a063-5f4a-a90f-8e83e2f611af', None, 'RFCx Guardian', None, 'Rainforest Connection'),
    ('9ff6e76b-11f4-57d1-8e20-6623f7f48a17', None, 'iPod Touch', None, 'Apple'),
    ('3fabb45a-10d1-5ef1-a481-a1d22b80dca4', None, 'SoundTrap ST400 STD', None, 'OceanInstruments'),
    ('da2d967a-bd97-5123-8eba-5dd500dda35a', None, 'Song Meter Mini Bat', None, 'Wildlife Acoustics'),
    ('0f741e3c-90f5-592b-98c4-2ae00da95ce5', None, 'Song Meter SM3M', None, 'Wildlife Acoustics'),
    ('1a1f965b-8a37-5aed-b632-8769e77f74cf', None, 'SoundTrap ST500 STD', None, 'OceanInstruments'),
    ('ec457fc5-28af-5710-ae93-dd8248744d40', None, 'Snap', None, 'Loggerhead'),
    ('e708c049-5ce4-5080-bd74-2b171be82db7', None, 'Snap-Titanium', None, 'Loggerhead'),
    ('de57df8c-a454-5407-a2f1-4f2f0d2cb0a3', None, 'LHC Cyclops', None, 'Loggerhead'),
    ('859847c0-04e6-50ab-8365-112ee74a53f4', None, 'Song Meter SM2M', None, 'Wildlife Acoustics'),
    ('8a19ea41-067e-549a-a1c1-95d41c24bd00', None, 'Acoustic Recording Package (ARP)', None, 'Scripps Institution of Oceanography (SIO)'),
    ('fcf0c210-7cb5-5a5b-97ab-88b3c2668efd', None, 'High Frequency Acoustic Recording Package (HARP)', None, 'Scripps Institution of Oceanography (SIO)'),
    ('5371fd08-2b28-521b-a41a-a803d4710024', None, 'Providence Node', None, ''),
    ('1f41c728-44f6-5b18-9516-4bc7f11b6f92', None, 'VHS tape recorder', None, ''),
    ('74c0f02a-ef68-5bf7-a72c-1ecf09b13e7a', None, 'Oceanpod', None, 'Bunintech'),
    ('22385c95-5d6f-5dcd-ad49-346f34c4144d', None, 'EAR I', None, 'Oceanwide Science Institute'),
    ('ab9c5769-611a-5183-8a76-3ee0cc6ea63c', None, 'HTD', None, 'Institute of Deep-sea Science and Engineering Chinese Academy of Sciences'),
    ('f7630631-ebcd-5152-810a-e0c4312cdc77', None, 'OBH', None, 'Institute of Deep-sea Science and Engineering Chinese Academy of Sciences'),
    ('358547c9-8387-5b62-a3be-4f6ce1c6e07f', None, 'Song Meter Micro', None, 'Wildlife Acoustics'),
    ('6999d6bf-f346-5a3d-b801-707b1ea9dfc5', None, 'AudioMoth-dev 1.2.0', None, 'Open Acoustic Devices'),
    ('c2b8dea0-e59d-5237-b0a9-60b9987bf340', None, 'D1000X', None, 'Petterson'),
    ('930b214c-75a0-5c7c-91e2-739b13f2ab9b', None, 'F3', None, 'Zoom'),
    ('9be5c3e1-4b1a-51f9-802c-166e5bb072a7', None, 'F8', None, 'Zoom'),
    ('1abeef12-0f2f-5a0f-91ca-427b8520447e', None, 'PCM-M10', None, 'Sony'),
    ('9e5d0a6c-5920-5979-95c9-dd6842ca257e', None, 'HydroMoth 1.0.0', None, 'Open Acoustic Devices'),
    ('4968012c-eba4-527e-b238-223549bd4e8c', None, 'LS-12', None, 'Olympus'),
    ('e2a8c595-9781-5267-8d4e-e9933425a054', None, 'SoundTrap ST500 HF', None, 'OceanInstruments'),
    ('a5bb8426-46b4-5d77-b83c-02faa04ab31c', None, 'LS1X', None, 'Loggerhead'),
    ('b35e4b91-c2a5-5f60-b918-f005574a88d9', None, 'LS1X-Aluminum', None, 'Loggerhead'),
    ('09d127ad-acc8-5f7b-b240-ab8182072e7f', None, 'LS2X', None, 'Loggerhead'),
    ('e41024e6-6b8a-5883-bd78-2e4a053c20f5', None, 'icListen HF', None, 'Ocean Sonic'),
    ('f3d65e61-d89c-56d9-8cdf-8724604e1c83', None, 'TCD-5 PRO', None, 'Sony'),
    ('e24bd2fc-f815-5956-854f-fce62bc7f597', None, 'EAR II', None, 'Oceanwide Science Institute'),
    ('f5959d66-83a0-5162-a745-9107cc39979a', None, 'custom recorder', None, 'Nortek Méditerranée'),
    ('963186c6-b0a3-5c2c-8f51-d840a8aac26e', None, 'AURAL M2', None, 'MTE Instruments'),
    ('9107daf6-6a53-536c-a57a-323ef56a54e2', None, 'Shake & Boom', None, 'Raspberry'),
    ('c672a2b6-39ed-529e-8bae-29f1c19fb3d4', None, 'Ares BB+', None, 'Nagra'),
    ('ba75c068-1cff-5d36-869c-9e22aefa705a', None, 'VI', None, 'Nagra'),
    ('dc9a4f6b-a542-5c6a-96a9-cba24c4dab5a', None, '788T', None, 'Sound Devices'),
    ('6a5d306c-f7c7-5d96-9d9d-5a5e556b8596', None, 'NZ DOC ARU', None, ''),
    ('bb6260d4-38ee-5d0c-a1d2-4758ffd2da33', None, 'BAR', None, 'Frontier Labs'),
    ('257564b5-0dbf-5571-912b-1232f303e409', None, 'SoundTrap ST4300 HF', None, 'OceanInstruments'),
    ('729631d2-9ae9-58b6-8b85-ea416fc324ca', None, 'BUGG', None, ''),
    ('a66301da-29e2-5c5f-964f-dc4398d8d33e', None, 'IOS', None, ''),
    ('b887d2d2-b486-5f94-a9cc-0b6de36d6258', None, 'AMAR', None, ''),
    ('6840675f-0d6c-59f0-8b87-604f9fc208dd', None, 'icListen LF', 'Ocen Sonics', ''),
    ('8166b32e-a775-53f8-a9d3-5c6dd9bfda34', None, 'Naxys', '', 'Naxys'),
    ('47275ec4-d570-5bfc-be32-7b86312dee7a', None, 'Naxys Ethernet Hydrophone 02345 TI', '', 'Naxys'),
    ('7f2e54d8-b183-57ae-b558-d8e8701c56bf', None, 'icListen AF', 'Ocean Sonics', ''),
    ('34c2fe40-6e10-5ec1-9b09-bd8c68854315', None, 'icListen SC2-ETH', 'Ocean Sonics', ''),
    ('fee17237-8e84-5895-bcfb-cd30d938d4a1', None, 'HydroMoth 1.0.1', None, 'Open Acoustic Devices'),
    ('34a91f33-ff6c-57fc-a277-e5013608ed73', None, 'SYLENCE-LP', None, 'RTSYS'),
    ('bdc33862-d153-5bf8-bb3f-f82876bc2fa9', None, 'Solar BAR', None, 'Frontier Labs'),
    ('01776453-7718-580d-81a8-1216c70b0ea7', None, 'TMS320C5535', None, 'Texas Instruments'),
    ('6e2796d5-9c93-592b-8f28-541d358ead35', None, 'Remora', None, 'Loggerhead'),
    ('6f31d458-c5f6-5327-9f87-7aced4057fda', None, 'Pi 4 Model B', None, 'Raspberry'),
    ('6fca6d9d-93cd-5d74-abf4-9d6b4ef961ec', None, 'LGR-5325', None, ''),
    ('234bfa00-dcd0-5873-8dcc-acd56563c5ba', None, 'SoundTrap ST600 HF', None, 'OceanInstruments'),
    ('308a1e33-bfe6-57ae-907a-c4927ca8f2b1', None, 'R-1', None, 'Edirol'),
    ('c3905ed6-b02c-5ad9-b5a4-59684eb53eb8', None, 'LY-S-01', None, 'LuYin'),
    ('d3447a8f-ac54-5751-80bb-2ded88bf5f2c', None, 'aiWLS-2BS-D/ZY(B)', None, 'Birdsdata'),
    ('8ea839cd-893b-567e-b9a9-ae3c071c6246', None, 'MAARU', None, ''),
    ('ed2dcc5b-a33f-52dd-80f7-1206da4739b2', None, 'EcoSnooper', None, 'AviCon'),
    ('91800641-b32e-54dd-947b-4a53dc833ec9', None, 'Test Recorder', 'test', 'ecoSignal'),
)

_PINNED_MICROPHONES: tuple[
    tuple[str, int | None, str, str | None, int | None, int | None], ...
] = (
    ('5513aa3e-2a49-569b-98d8-b7dab85b0dde', 1, 'AED-2010', None, None, None),
    ('b477d19a-cfcb-5ca5-9656-d31e4c7130a5', 2, 'AquaSound AQH-020D', None, None, None),
    ('9af9ba77-77ab-575e-aefd-6a57ae7da937', 3, 'Audio H2a', None, None, None),
    ('0d565da7-f10f-54e1-ad49-f2e5b35aff2c', 4, 'Audiomoth 1.0.0 built-in', None, None, None),
    ('746f7a4c-29fb-5501-a882-d25ba8f809fe', 5, 'Audiomoth 1.1.0 built-in', None, None, None),
    ('0df30f5a-d1ce-5fdf-b23e-312222a672a0', 6, 'Audiomoth 1.2.0 built-in', None, None, None),
    ('34f3905b-d637-5cbe-a6d6-1f7af6826401', 7, 'DR-05', None, None, None),
    ('b7608233-98e0-5b14-a0ae-1ea4887793f1', 8, 'DR-07 MKII', None, None, None),
    ('629c17c8-bc89-5521-9832-972ab1a3485e', 9, 'EM172', None, None, None),
    ('0e87a045-af58-52dc-93c5-811400d1a306', 10, 'EM-2800A', None, None, None),
    ('0f3e5e2c-c12e-5326-ab1d-52bc623a30f4', 11, 'EMY-63M/P', None, None, None),
    ('865544f2-a5b2-5cce-8b6c-c3dd96bffb08', 12, 'FrontierLabs Standard Black Microphone', None, None, None),
    ('a5a633bd-ad36-51af-85f1-6444196a3fea', 13, 'HTI-90-U', None, None, None),
    ('470642b5-d570-5026-bc93-08b8962a4e5d', 14, 'HTI-94-SSQ', None, None, None),
    ('65828ca7-07f9-5a90-8266-36523b6f346f', 15, 'HTI-96-MIN', None, None, None),
    ('097b613a-4f8d-5c09-9469-1f8926f2ad14', 16, 'ITC-1032', None, None, None),
    ('73b48cf9-6c8a-517e-a322-e9a3e996fdfb', 17, 'JRF', None, None, None),
    ('3ad649a5-7360-5abd-9249-471d105f9de6', 18, 'Model 600200', None, None, None),
    ('8dd20200-ea4f-5b89-b973-09fefdef7f27', 19, 'Pavo', None, None, None),
    ('3afed0eb-421e-5793-ac30-231785b40846', 20, 'Recoti Microphone', None, None, None),
    ('64ac9344-2ade-5570-a80b-8110c95aaec4', 21, 'Sennheiser ME62', None, None, None),
    ('6219a7db-2961-519d-bc66-2dab4be85711', 22, 'Sensor Technology SQ26-08', None, None, None),
    ('2a2dcd12-1334-570a-ae6e-8e5dd98d87fd', 23, 'SM1 standard microphone', None, None, None),
    ('9d49f8f8-4f61-51b9-ac42-5476cf9b4bd6', 24, 'SM3 stub microphone (built-in)', None, None, None),
    ('b09e01d0-bef4-51d7-ae9d-6453b2a49e9a', 25, 'SM4 stub microphone (built-in)', None, None, None),
    ('e3be6a16-1d33-5a70-8c04-92305ad58deb', 26, 'SMM-A1', None, None, None),
    ('10da089f-9a1e-5ac7-b700-28dde34fd818', 27, 'SMM-U1', None, None, None),
    ('09f03041-ae08-5baf-af85-1329ca01f589', 28, 'SMM-U2', None, None, None),
    ('2d80f8d7-dfc4-5a8f-9028-45de5ef82425', 29, 'SMO', None, None, None),
    ('2b2c5804-5ce7-5acb-912b-a1fc362e8bdf', 30, 'SMX-II (after 2014)', None, None, None),
    ('46785c48-2741-5570-8f1c-f0c12fd3dc89', 31, 'SMX-II (before 2014)', None, None, None),
    ('9eabd1c5-83c1-5084-bd54-c0ac9d3e6ed5', 32, 'SMX-U1', None, None, None),
    ('e1a71145-0605-576d-8b42-827a058c669a', 33, 'Song Meter Mini built-in', None, None, None),
    ('d0b869f7-6b03-585c-93fe-a6be7c11589a', 34, 'SoundTrap', None, None, None),
    ('473eac0a-b334-5cf6-bef5-e5040d8e225c', 35, 'SWIFT', None, None, None),
    ('0a72bfd8-db9e-5f61-a2b9-025ba6151787', None, 'AUSOMS-mini stereo microphones', None, None, None),
    ('a6ce1ab8-f233-53a3-bcd7-f2dfb8334d26', None, 'icListen HF', None, None, None),
    ('69cc42f8-93a2-54f0-9f5c-6ec2f5530164', None, 'DM-620 (built-in microphone)', None, None, None),
    ('ded4396a-8354-5cce-8c6e-56ecc7b38cd5', None, 'DR-44WL (built-in microphone)', None, None, None),
    ('7be48121-d915-520a-8ea6-5c0a5cd9db33', None, 'Sennheiser ME66', None, None, None),
    ('82bd68f6-8452-58f0-80a2-7d48bc228550', None, 'D240x (built-in microphone)', None, None, None),
    ('47b0cd22-203a-596a-8d08-5a26b076cccc', None, 'RFCx Guardian (built-in microphone)', '', None, None),
    ('3f6f36ac-9c52-5c9c-8a32-b5b7b3d93274', None, 'MICR 020M', None, None, None),
    ('056da591-74db-56cf-8057-2e25de137e52', None, 'SMX-US', None, None, None),
    ('6616d069-7282-51c1-aa6f-c3198e08d200', None, 'Song Meter Mini Bat (built-in microphone)', None, None, None),
    ('9379b1bc-f7f9-5081-b796-b0e78454546f', None, 'SoundTrap STD (built-in microphone)', None, None, None),
    ('fbd91d78-8f5e-5c99-acd9-057bfe66b8f6', None, 'SM3M standard', None, None, None),
    ('529ae8c8-e809-5a12-bb8f-59ff05f93f8c', None, 'SM3M low noise', None, None, None),
    ('b968d57b-d998-5b24-a0a5-9fe829e13eb7', None, 'SM2M Standard+Acoustic', None, None, None),
    ('550b7fad-84b5-55c2-a4d6-7cd69ff15585', None, 'ARP (built-in microphone)', None, None, None),
    ('10963b9e-0bbf-5790-a94d-046d066240a3', None, 'HARP (built-in microphone)', None, None, None),
    ('191af0c5-6430-5cfc-acdb-12e276624ba3', None, 'DolphinEar', None, None, None),
    ('1fd5b7d8-565a-504d-8d3a-f33682cfc550', None, 'HTI-99-HF', '', None, None),
    ('37830696-e157-59f5-be58-862ae5df77af', None, 'H0118', '', -153, None),
    ('d1059865-b3c1-50f9-9ea2-50ae9e53a4fc', None, 'SQ26-01', '', None, None),
    ('9dfaacbf-8c42-5f3a-b6e7-1d1268da5421', None, 'H6000', '', None, None),
    ('2ad993cd-e697-58fe-bedf-0aa12b116c6d', None, 'H12700', None, None, None),
    ('49337243-1607-51ac-953d-6a6df7d08982', None, 'Song Meter Micro (built-in microphone)', None, None, None),
    ('f6ee15b7-24a9-54c1-aab6-d621b8a5bcba', None, 'D1000X (built-in microphone)', None, None, None),
    ('82712fb5-8c98-5cbd-841d-9d6b7f31d4d6', None, 'Aquabeat hydrophone', None, None, None),
    ('277749b2-5a8a-5d61-a29a-2378195cbf75', None, 'HydroMoth 1.0.0 (built-in microphone)', None, None, None),
    ('16732299-722a-54dc-997b-a567eaf641ee', None, 'EM272', None, None, None),
    ('e108a01d-743f-502f-ab27-4dc5be1a444d', None, 'Acoustic Microphone Stub (for Mini family)', None, None, None),
    ('9b6f5a8c-b900-5561-9b93-e785d6009898', None, 'EM 3', None, None, None),
    ('ff48d292-41df-5267-bbe3-59474005a611', None, 'RESON TC4014', None, None, None),
    ('e4ba67f3-875b-5ca7-bb4a-420b2a335ece', None, 'RS&BOOM', None, None, None),
    ('5b931538-bb4b-5f7f-983c-108859ffa0fd', None, '4518-003 Accelerometers', None, None, None),
    ('f9d7e529-fbc2-5e80-a652-1e1b79a2a60e', None, '4006 Omnidirectional', None, None, None),
    ('dff5cd48-c16d-59c8-b0cb-3770e1d541d5', None, 'ST450 Ambisonic', None, None, None),
    ('74b847c6-2ecd-5a4a-a37a-14b32edeebcb', None, 'NZ DOC ARU (built-in microphone)', None, None, None),
    ('a1280e9f-6ab3-562c-87ad-552cf46b3338', None, 'JRF C-series', None, None, None),
    ('ca64ddf2-dc7e-5cfd-b60f-1f25b293fe3e', None, 'BUGG (built-in microphone)', 'SPH0641LU4H-1 PDM', None, None),
    ('54fcc1a2-87b0-5755-a4a7-c0706f840f01', None, 'IOS (built-in microphone)', '', None, None),
    ('ece3a99d-fe8c-50f6-b331-c1a43d9deed0', None, 'M36-V35-100', '', None, None),
    ('b0042365-2890-57a7-b0b5-38c5ebbb5595', None, 'icListen LF', '', None, None),
    ('c32acf42-e48b-551e-b07c-7cb9cd815bbe', None, 'M8E-51', '', None, None),
    ('02a23c21-6f5b-5924-b4dd-2bcb64aedb91', None, 'M36-100', '', None, None),
    ('429c1e03-1407-5474-9dd7-3e0b8acc0af3', None, 'Naxys (built-in microphone)', '', None, None),
    ('60c88884-c9e5-51f6-ad08-4a1169f05ff5', None, 'Naxys Ethernet Hydrophone 02345 TI (built-in microphone)', '', None, None),
    ('04968b50-07bd-5703-aad9-2340d1c59ce2', None, 'icListen AF', '', None, None),
    ('0583d63c-668e-545d-a056-9c845c2e8c1a', None, 'icListen SC2-ETH', '', None, None),
    ('a9a327e6-9753-528e-aee7-3bddf7e1b44d', None, 'HydroMoth 1.0.1 (built-in microphone)', None, None, None),
    ('10a05a47-b93d-5539-b811-86247efdc798', None, 'HTI-92-WB', None, None, None),
    ('ccb93be7-decc-58c5-9a4b-20cd6c620a29', None, 'GP-1516', None, None, None),
    ('e9228224-de4f-526a-9e7f-97873d0dfc57', None, 'BII-7016', None, None, None),
    ('40a92b5d-da98-5e52-b8ee-f1c4689bfb88', None, 'custom-made with PTZ disc', 'commercial piezoelectric ceramic disc transducer (Ø 35 × 0.47 mm)', None, None),
    ('7cb840f2-decd-52fc-8b55-a14d3e5e8875', None, 'custom-made with PTZ tube', 'commercial P5 Ultrasonic Piezoelectric Ceramic Tube (24×20×20mm; positive pole inside)', None, None),
    ('6251e1e8-1b4e-5b35-becf-594f38b4bdd6', None, 'LY-S-01 (built-in microphone)', '', None, None),
    ('076a5cdc-d37d-58aa-97bd-b3f155f1600d', None, 'C57', '', None, None),
    ('7e5889bb-de86-55a5-8a20-2cccde867c80', None, 'HD-18X', '', -35, 68),
    ('8a118469-209d-56d7-b1a7-d5fd509d6468', None, 'MAARU (built-in microphone)', 'MSM321A3729H9CP', -32, 80),
    ('67f5fdc5-dca5-55e9-9ef3-7909c87b9832', None, 'TRRS mic mono', '', -24, 80),
    ('43195b32-39bf-5cc0-8921-568655028c19', None, 'Test Microphone', 'test', None, None),
)

_PINNED_CAMERAS: tuple[tuple[str, int | None, str, str | None, str | None], ...] = (
    ('f22e0d91-860e-548c-a818-3b708848c9f8', None, 'Test Camera', 'test', 'ecoSignal'),
)

_PINNED_LENSES: tuple[
    tuple[str, int | None, str, str | None, str | None, str | None], ...
] = (
    ('74a2c02f-553f-5f3b-b03d-4f9d848270fb', None, 'Test Lens', None, None, 'ecoSignal'),
)


def _pin_table_uuids(
    connection: sa.Connection,
    *,
    table: str,
    id_column: str,
    match_columns: tuple[str, ...],
    entries: tuple[tuple[object, ...], ...],
) -> None:
    pinned_uuids = {str(entry[0]) for entry in entries}
    existing_uuids = {
        str(row[0])
        for row in connection.execute(sa.text(f"SELECT uuid FROM {table}")).all()
    }

    exact_predicates = " AND ".join(
        f"{column} IS NOT DISTINCT FROM :{column}" for column in match_columns
    )
    exact_sql = sa.text(
        f"SELECT {id_column}, uuid FROM {table} "
        f"WHERE {exact_predicates} ORDER BY {id_column} ASC"
    )
    ci_name_sql = sa.text(
        f"SELECT {id_column}, uuid FROM {table} "
        f"WHERE LOWER(BTRIM(name)) = LOWER(:name) ORDER BY {id_column} ASC"
    )
    fixed_id_sql = sa.text(
        f"SELECT {id_column}, uuid FROM {table} WHERE {id_column} = :fixed_id"
    )
    update_sql = sa.text(
        f"UPDATE {table} SET uuid = CAST(:target_uuid AS uuid) WHERE {id_column} = :row_id"
    )

    for entry in entries:
        target_uuid = str(entry[0])
        fixed_id = entry[1]
        values = entry[2:]
        if target_uuid in existing_uuids:
            continue

        params = dict(zip(match_columns, values, strict=True))

        # Tier 1: exact attribute match.
        row = next(
            (
                candidate
                for candidate in connection.execute(exact_sql, params).all()
                if str(candidate[1]) not in pinned_uuids
            ),
            None,
        )

        # Tier 2: unique case-insensitive name match (preserves admin edits).
        if row is None and params.get("name"):
            candidates = [
                candidate
                for candidate in connection.execute(
                    ci_name_sql, {"name": str(params["name"]).strip()}
                ).all()
                if str(candidate[1]) not in pinned_uuids
            ]
            if len(candidates) == 1:
                row = candidates[0]

        # Tier 3: hardcoded legacy data.sql PK fallback.
        if row is None and fixed_id is not None:
            candidate = connection.execute(fixed_id_sql, {"fixed_id": fixed_id}).first()
            if candidate is not None and str(candidate[1]) not in pinned_uuids:
                row = candidate

        if row is None:
            continue

        connection.execute(
            update_sql, {"target_uuid": target_uuid, "row_id": int(row[0])}
        )
        existing_uuids.add(target_uuid)


def upgrade() -> None:
    connection = op.get_bind()
    _pin_table_uuids(
        connection,
        table="recorder",
        id_column="recorder_id",
        match_columns=("name", "version", "brand"),
        entries=_PINNED_RECORDERS,
    )
    _pin_table_uuids(
        connection,
        table="microphone",
        id_column="microphone_id",
        match_columns=(
            "name",
            "microphone_element",
            "sensitivity",
            "signal_to_noise_ratio",
        ),
        entries=_PINNED_MICROPHONES,
    )
    _pin_table_uuids(
        connection,
        table="camera",
        id_column="camera_id",
        match_columns=("name", "version", "brand"),
        entries=_PINNED_CAMERAS,
    )
    _pin_table_uuids(
        connection,
        table="lens",
        id_column="lens_id",
        match_columns=("name", "focal_length", "max_aperture", "brand"),
        entries=_PINNED_LENSES,
    )


def downgrade() -> None:
    # Pinned catalog UUIDs are intentionally preserved on downgrade so previously exported bundles keep matching.
    pass
