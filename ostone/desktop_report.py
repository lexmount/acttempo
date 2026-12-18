"""Build a binary desktop comparison from a frozen macOSWorld inventory."""

import argparse
import hashlib
import json
import re
from html import escape
from pathlib import Path

from harness.reporting import charts

from .desktop_evidence import WITHDRAWN
from .paired import case_link, table, task_view

SOURCE = "https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/"
PRODUCTS = {"skydive": "Skydive", "freefall": "Freefall"}
PROFILES = {
    "skydive": {
        "e6867497905abfbc1d71549657f032e88a388b62df2e21e108d56558a6e4bbb7",
        "e4e21fa3ae40e929560f86621e2038e2da617c8813dc94908c0c9d8e66db123e",
        "95b6fe7ed8373ed2c70e7a9caa23e183ab5eaeeac488a2a17871952e86d1a6fd",
        "51336e87429025820acaa82f94c27320f7264fe209312663acf6871b0c512e5a",
        "f63bac097ca1151979d76d2991f8a44bf091a6699dcb6f8a99a1c20b24156447",
        "9786dbfa50815739a76b8afbb24383d56674846017a967255670de120489a833",
        "7a83d08648714ed58219662bf6fb0f71f32e2945dd47141aa30eadc3687f91c4",
        "785d2ad17c4c12d7f518c87926e5da17f47d1aced57b188ca3e6cdc499c57618",
        "fc7cfa41f2f455df2ab96f1454ca88a79068df1e37055ed2921070323e1deabd",
        "6e3423842ce894c5616a1338bef5d8022e88e4a952d8d83770a8ec0f03d1bedf",
        "4f6a09ecf12faaba5ff574bd82b8fc5e68de4442d90c07c290696f6555727c78",
        "38526895e6e9545d36d8a4c7ac446a1aa769f1b4a507a422f034572ed3884ab1",
        "1a49ff27d6608871bb304d1696518a2e68c2a2df5829af72ab5529f2ca4f1a6b",
        "6e17f8ab8ec3102c8c4b3ac8711d940ed8fce478149b2a51a34cdfe2018112be",
        "f87af54f4dc9080766c3f4650cd0ed485211fa5592f0bd8924ee693182870d10",
        "7932e80161df89c185962eb0809dc6c59f4a47e48f3581c773267b4a7d9e8761",
        "322a72aa8658dd0d586f2a0befbbb3e025c70fd1e1a8e2c6bb8eec04fb241ab0",
        "22f8a016c94c6f75b6e38bb504da8e71b28826a806d120ca5e5cc57571df4a49",
        "ce47e57d1f3490e0d92749db1c857f05529dea85c6cb43153628ea87fb4f8805",
        "96e55786b251cf0eca63258c4531846302c5d35057023cea4f92fd882ec621ff",
        "5951968cc16dc98ac36c733abf9f836d214381f5e404692bfe09f3073cdf4f20",
        "7d7f26e297f1ac3ca873a5899bfd21e254027bf0ef39fa1a41f945c8c461bf63",
        "ef4610d6c34c5fd345fa61c65e0d7abc8ba6613a94c1f092a665dc6daa76b76c",
    },
    "freefall": {
        "e80a28766fd64ee7739bf234e3f31dcab1612114c682567560d446f5cfd9c581",
        "ae210ad3f9c9ee31a39bd1fcd7585d1bfb057b9e0f08807a44afe40da73d13b6",
        "f62e0434e81b34da7f8a6bb8bb493423352e2b691723bf5c96d5fca0c9d0bcf9",
        "ca95467f2eb145d2da565f90a8d45c9f8a707e4e0e987895faedf9d76bae6075",
        "7c5ad7be7da889e30b8b683395ad7bcab2729076caf4e260ab1ead0c7b460226",
        "860cbfb61e5ee5feddaa10224eeb86697815e7d8d000af6fa90137e527413f82",
        "3dfe82def7b556b3a1154c939af98da5c0cf296c8e1acaa53ed05687eaca4707",
        "ff0fc0486aa2c0bfc5d444bc5240ba3fc439f18eba85516b7aa5b5dcf9f17dc0",
        "75256d916b9a62badb971bb54763f32e8e087dc0a223243a48234fc61e237364",
        "5600b8d870212e26324328359517c21b2ab45c50b624b566048682f494b81427",
        "405ee7129c9c43be9e42b700e51ab09f626d51f56f808452ef3c5a68d65ec525",
        "848821e933dacc4b9550bb4bdffe8a1cef555438093094d6742b785dc8781d46",
        "561dc3d60707b0959187d48b05844e72ee0d6b33c121cb5acfabdf5b62a63194",
        "fc3c39607c1aad4644773dc5286d10bdb101d86dd12e39f3d6491928bbff107c",
        "7cedcbc057657e3c12636316a858c774fe95f4a9e8c433070384b76de304b71d",
        "4bf5a2703a24bd571cd5d9ece5d2ec0816f97904c09ca9cff2b21f163e9a1acd",
        "1a556a5cf6f540a99e887165a33bb58a4350c6ec1404c3c3bc905bce158612b4",
        "5cbd329b40137bae1df4035bc7bb26943669fc8d5e2c55c41476bdd7135328c8",
        "24cc2e9966fb17bbca7d09bd9e8e2a112dfc1bbd9913e7b60634f82894d13119",
        "b5f4687a6fd36f88e5a964740ac2c8e934ac2269449268fe4ed8f3d96a65908f",
        "f71e85c54f69903c5056d4a8cbe000d0a3585916acb841ebd6aede8ac399149c",
        "1229768862d4f1b07a4a2cc55407662f3a8b75fd708aaad9d18ff41c36c18154",
        "5a1e192f218a37b3a4b8bb8589edc5e8c7ed745cde7e06609cdc396bb9e82c73",
        "1def2e27bb9d19b1c7fec48acf6d2dd75ada18879ba838d55cfe6dae1d0b26d1",
        "3dd32ede02759633670caa8c8eb0e588e5d8da9b0880987f11a281e8fe3cc9f3",
    },
}
LABELS = [
    "Chess",
    "Activity Monitor",
    "System Report",
    "Voice Memos",
    "Dictionary",
    "Maps",
    "Stickies",
    "Regulatory Certification",
    "STHeiti",
    "Klee",
    "ColorSync Utility",
    "Siri",
]


SETTINGS = [
    "Volume 50 percent",
    "Volume 25 percent",
    "Mute",
    "Hide Dock",
    "Scale effect",
    "Key repeat rate",
    "Delay until repeat",
    "Notification previews",
    "Screen saver",
    "Red accent",
    "Orange selection",
    "Hover typing",
    "Hover text",
    "Zoom shortcuts",
    "AirDrop visibility",
    "Focus visibility",
    "Dark appearance",
]
SETTINGS_PROFILES = {
    "skydive": {
        "26eeaa3607a8453c726ada4cdc7c579b48a0caf4e03afca5f62ec0f3cc742278",
        "704e3eb887537b437d1190b447f8673415be0851eb1c047038424175c27f486b",
        "6dd67cdac2b84e90afc919a57bf56fd476bb40a64f8bb0924a833454f6c5e5f2",
        "d773ed5d685d7271c866ab7c3b0cc60016a9bdac45e3dd63e21bb6a72cbb6a43",
        "355ed171619b22fa78481f032174eb2f437ec63292863cb6389e01991eff2f19",
        "4c18d578fa4f07356cfabbccd7dfdebc2323faa405bfdb23c2d1b90a19245351",
        "2ba1d9b9037f22e7f96ad5de1b7209d25fff7a15255ebe20b7298b1d39939398",
        "38856baa8038bd3402e7c62487010958217d3545616dab955184a084dafe6b17",
        "cab9fec73db4da33283b257b1107d38406c7c1b59033a90b40a6e2550b1dc8e8",
        "44f677e8111ffaf4a8d144341721f36bcd5711af88d376755504112d75716a60",
        "f0d5128ab1679be579879bd1e5208e1e57985f5d0dc46159c163b6a9d857f531",
        "98db700133a34f8f9a5bbd72e9399265d1f413d7b7e499c68d6d5627f11343df",
        "2111ef720ca9d710b1337aac3cb03bac7d153161ade0164a54438de7767ddb54",
        "8c1b47f19e481cf64e79e394e1b32df1633f1c9eb13b6331ed7665de19702173",
        "24b6ca1a727ed09be85279dadb4408f971b447f42546e5dd518bd612f4d6bc4b",
        "72260ec764033a49d33eda15cee59abc3897ec058e17629edfbf9988d54fbc47",
        "e0772879c46375138b95ae8b22af38a01ca8b3722533cc6256d2740952373a53",
        "ddd10eb4cdbb9428360306a761a27f0e481f786b6e06761cd9dfec401cb33f68",
        "e2177442e5e6035d3a65c5070bc055194695f7b929449cdcbf3970422305f60c",
        "000ec3f067e8c34e0afdbd53979d040ccca9c492fc9b97fb6066b4bed53a4943",
        "bb8654d423a52464d307ea9de48e1ca456b9cfcc690b509a3dcedf3da582b92b",
        "a5e6aa6759031ddefa55999700b862f5d85d49a8118e3a49cdf5d3472560ce57",
    },
    "freefall": {
        "54afd0c0b4c96afd6bb814ee8f197e6b328e015de5635a3ca55d1fad321c10bf",
        "104609def9195c68c8d98c146dcb0d6a1c431332137ff142483e6e18681b871b",
        "71c7ae2efb1fdd044be77224dd0e666249e3a228043eee1ca105c4352f085953",
        "62b8b925c5bf87e9b500c812b728cd277ec5c3013dc5b7a00fbae1666a56c417",
        "62afacb5418ed7e6a9c9172b2576574de653995f0ac283e85bbdeb5cbaa99078",
        "e77e75dcc77cacfa36490a7b63399e0163acf45de05945fb49bc03e31e90f144",
        "7ff796d347044a5d28ce8e8b2c5ad112bc349340a1dcb9b15cf9b2d9c5e7da6f",
        "796686be4afc58c647eedb3587dc4ecb00c57a79beff73ca11bef8397f279443",
        "e255a649cc309b3552f539859f58dbf2cadbaee62951ba7faeb0fbbe77cb6f30",
        "9caf0af86b2fb2b0028bfd2aea13fc0d46f8a71d07ace080ed3e71e3111d2f39",
        "862585c434934d0ecf322be243dadadb4df29cefb4ebcae1df9be8b34b33d730",
        "f3316e4b3079bf8b44e0937a1cb773765fcfabb53672848924b1194128f866a4",
        "a6fb1bd8a123ffd521011dd1cc95cfc1714053ffe3d569b69ebd210673754487",
        "57c35494f37e783a1e7d8197a2b40924c599d8a5f2e71e478fce8dacec4809e5",
        "0ea4560ca6f83398769e963684683accf3facfefcc0327fe3b61940624450fda",
        "fc1adab7eb6d04b5f2c4891047279b07e70648cb50cd76d9b3a40a1d8ea1c25e",
        "f9b5e940457bc335c3fde76ab032a13bf5c498e5c8f175edba8f7532df49d066",
        "e6ae0fd757024500190e8384401e5df496339a708bbdd96af619daa22ed4335d",
        "7a33d4ef740230841a8e6ce88490000e48a5a887776802fa672ba485dfb3d974",
        "ab0b3c1b9f102e2f0ecc6e04c46b104a9d5735c6bdceab7f5d0c4f2950399852",
        "a994e77704a4b559efa23696f17c619be47f53f602a2dc304f157b4b6553c365",
        "8b9dfcf827224e6cbf120608ff1831c2264e170b427da3af1a28a2f768eb6526",
        "057fbba0f885693e2795e2126c5465943983ab500fb1ea985cc320a41fcf0f08",
    },
}
SETTINGS_SHA = "72c5317b5af543d0dcc8842d210d5fe12b26d0d9ba9aad3841952c350d0cc498"


def sign(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


CHESS = ["Metal board", "Three moves ahead", "Computer vs human"]
CHESS_PROFILES = {
    "skydive": {
        "f6c65bf349b2613f6413dd78d74a87c38e502bbd19dc5a7376e1713977597491",
        "a9491af2f184d9a330b72b4b437103d006359b9552eae877aa4c195df6ea3d6b",
        "2eb5c65670726ed6d371978e653f3654a42e11ae40652de5f889c7af5594dd9d",
        "dcec30e2064feb08e2af3e9cd6ba1f85ee42ea5ce89273875a92c4696a13eb18",
        "972ba15ddf0df3bf431a5bffe987cbd2a7d2a15bf4fdc6082e28f20c35346729",
        "97a67385d9570ad701155c92517b1f344ee1bbfc93cd66c0aa0e29c8a2b968df",
        "8c9187198b8d869f297f8574391509c4169137c2c8cc4557e5ebb4abbccc3b86",
        "d02513e6b1d32eba8972192bdf8fb0f36ffd5833ed18c0313236ebd652c29bf3",
        "93d2e09a0e14586fbfba77f85f118ac8e46bc28aba1a3650e379bd023aef244d",
        "011068074b1a4eae1adf174e28d81fac18ac399a3be0971892e41cce0f750a19",
        "500c0569fc881a8a1d56c5befcf2a399c9f83fd530db1577c9af030cb47b6be2",
        "99db38ee2b1fad10eb3003b245dacf4955344f74a085426c87458edd6847c4aa",
        "ea1f1b4c091ddca83103f5344672528c1f8f325075153549b054c4ddfe783987",
        "e7c06c8665f048255e6c1714384cff6a40823b7ad7954978d81a15310c519f83",
        "cf270da4040bdffff5b219f5f61f26e7f519ba50b2d758b977502b431880136f",
        "f3788a1fceaf65cae68f62c102ee56926dbe951a5421947cae8ee248cbdc8411",
        "9294868bcfc139cbe1a434613c9931ede97be809df4940fa43648d4ab4174370",
        "8f1c9765d202929b91af884422071ba93d95a8143e7bcd04de54cc5e28f47a5b",
        "4a00d65ad2fda15f4543327a81ca4000ddb62e8e110421ce3a301539c7f7974f",
        "9f83ed9a9b55acf6f86c7362c6f44dcdee93d4e75a8b98583cb774035f1baf0e",
    },
    "freefall": {
        "0bee2123631b060138f69ab56264e995d06a3a292d7fa201dcb50629cbd9517b",
        "aa44e0be4b601bc6b5ffa84d3552c1386b21961eca03b58e028f32334845b51d",
        "8697148ee5e688ed86cbeb11c354813bc004c320f11aa2f3b39216327eeede7c",
        "b89f36cf5035c13dc637cb0926f9ae19d4c381191f54408383d08f616c022567",
        "71b467601c38be8399c4f0a4c283949bca9f3ae6cdf66150313bef6c3785e2c9",
        "81e3562c0a9082d670bf18f83c64c83375b5b5b7d1eef7978bfb9eeb28914ad1",
        "a8ad896a515214cd04f18d5e892b73bc93c334aa04eff496d77d1a0b90db631d",
        "4581b8237aa3b626385fee6cacc30b29040cec5c332ac4ae22611b4a993b853b",
        "223788a4c1840e6814fe2f4869682c991c89bc7cf52a4696fc0ad44f185ff55d",
        "1736ae961cf05d6cd9f1a1f985dc55379348e85b7ed9fff3d0449f44bb49f084",
        "76d7ad74a381a332ac49a6d3cfea2f5ca329a39d24878b9e2ddd936560ab07a6",
        "a0c1ca020a8dd62f7fd24d8244b447412e0923cd93364c2a7e960723e3b61f4f",
        "1105e3597c8ed618f1712cc30ccfdaef07f5fe4e6c6237d7c807c8f7af416a01",
        "c993fb6e0573f091c89a067c0d8f307e80e5b8e314c0008097f813eec61d2464",
        "3c270669ab1ed15a1327195d0714d93be976db92fbfee4a51708e1912d7f5cec",
        "a69888b143dc8da4c341fd8f22f90e5594fb6c260c8235716d79abcd09a5548c",
        "cae423a22194f69411487755f42c83d92466ee47cf5ec174ac980528bd4c774c",
        "59c037327e4c346298dd531ec380096b62bef881cedf0170f6d1f730882a3c47",
        "bda15a62d587dca2ecd44a049a42d10fd9399d61db807a3ac53355b1184efcc7",
        "43f090f9c234360dd2c8f4530edf1b90ada097daf689b7cece17ec8064a56adb",
    },
}


REMINDERS = [
    "Complete Call him",
    "Shopping list",
    "Complete Easter egg",
    "Oslo checkout",
    "Bring home the cards",
]
REMINDER_PROFILES = {
    "skydive": {
        "c7956b731e96b1048ac1173b87195f4fbd7eb6598015924b026512634f95ebb0",
        "eb9aeb70f7b0845d8472eba967deb09b8c659eb9f858651006f8c57ba8329859",
        "37beb44c758de937d07fd08a519b56cde01451247b0bac5c7b5051c1d1839d67",
        "3060e46443be8bdddf151375aa809a0222ec30b0a629b6163ece4c02b3156804",
        "83ab6e247ec9a5607e7004041ac1d5a3eb502849af05019c31636b770a9b341e",
        "899c8609b7d037b7f034eb01d082580c72313619ca4e6891b5206eaf0282e5a9",
        "3e8f0780d251778f7ac624116883b0d3e707e0b2482c7f191328b847e0b995ff",
        "87cb2e87055b9da421311449770dc067d198871e7e8c2bdf3732e2ae1346923a",
        "289e60aa6a499840647689ccf8bf6ed63c0206b4b805ea5090e5ad68c20853ca",
        "e039d9e1c186eeabc79f711dcc7061eea650b701ceaa1a85751663732e5bb8c4",
        "6ef4a1dabb269ffb0bc606f71e363e9e4f6af52e4b03526733e7b98f3b61677a",
        "d702eb6c7c0eccba2c826ea5d5a065199e271bf010971d453828d7a51431eb75",
        "caeae460df32d80c5441a1880f79fb585e7832712c102416faa20f0cadd15858",
        "55d6ef021940d4f4a1b716ce80baecf4db6ae452b13519c1d22e3f34808e1299",
        "708c4af91e86c83249829ae5be5b9bd838a9eb3ce4c9be98b0b9c0bab8ab7723",
        "301c8f8438d735d10c432849f6b4a8c420934f15d4d4067214ec08edd43f8a3e",
        "d54aedcc075d4d5d5706d4db2399b3bdf2f3e244c353e69c690c957421cd3934",
        "3ba17fd537c9a2f8d1e29c5bbad8f252fa91fd3e21a84560cd780a290aa07276",
        "3f04c1fbf108866d52d3273a72a4d4d279888a012fa7b9bbc34b1fb9718fdf7e",
    },
    "freefall": {
        "5eac5b3f78caf4e43bd822d2e9eacec2e3eb4cafb31a18ffd3082abef65d5bb3",
        "7b9c2091428c6d3c2f5f9b81e738c3bc90128ffaabd71012516ad787637c83d9",
        "2bb3877c061b15df58274ab26f3241f83bd2174214ec4cf19b07b1257000e3c5",
        "17b297d61cf9076c021cbb7930e7deb2ea486363242e86aca4448940656494f5",
        "9a600deae9ce30fa0fe96c008fc16082d71dd0cb188ff17688190023e4cc501a",
        "b8aacbf33640aa1c5e6b6c63697c5c1d895996df63b0e9e765e455f6d910a64c",
        "8dc9c528d46b8e103cd727fbab5e43ae04b5c388148cff507bebd085b7b3f09a",
        "d718495bd975c9a9a09c42b0d7410ba2ec1b80165056fe520b5006c7802ddab3",
        "2c0b43976745c277466d5594608c52ebfb4c7e0ae04a7c8a5221499d9ba9f566",
        "c9598d526387bb00ea1bef07dc169dc46f62a14a2583e158b34c0869269527a3",
        "4d3aefb17a382880799ab8b38b55a04d2dc3293bf5aab102f556eef1cfcd0f11",
        "087931160673c3c3e88abb4c3e04248c594d5636d760b447ec11ff6796e5183b",
        "912d90943b18bd68d4af6eabf2f7dc82ef0f8edf3099f92adc68b2596d99fe7c",
        "5f64c7b8f730b7703ceb2b930b5a179036821a1aeb060a0f3d2445613f889f6b",
        "776d658804c23e9684b6a8f8f3e876d7eae4ee78d04d02c110c91fb66ff42eaa",
        "761b5a22cf4da5dd9839c174ec6fba05a9adbd117aab0ab5209dc4294bc9ec27",
        "7a305005c015ce7a3b9663377a07d14d246e3c8d536e11d35bc26b807a233b23",
        "7991e8cec0b2ccfe0922286bafb296e246a806a0f842581f202166e2d90bd5cf",
        "a32214512cade8471adb838401810b2503cf917e2001c7ffe300d61464af6ccb",
    },
}


CONTACTS = ["Ong KC", "Yumi Asai in Work", "Create Work", "Delete Shopping"]
CONTACT_PROFILES = {
    "skydive": {
        "d752516ab97f652f407d509d186ff64aff27c782b530ca8f8b37f436c068b757",
        "e478b6a4f4b01fc207bf3ce963f8520c592f0098374d37278eb8114534c1fbf7",
        "c9a364feb161da54311fd4283c80b767032779b11999fa7a0a5dfa1bc5417177",
        "d414ddd01586ed95366b5fc78b44e8adcb7a5b67c9c39f2180b7077aaac09b8c",
        "b7df9364447e4951b3b658deee5a5572487500ff44903992cfccc18287199b2e",
        "d132b7edab236dee6737a472282660cfd1aefb65cac74dc0eb0420357056426d",
        "5ba822d4f6a5db9b45d688338d918112a43c9a9aa26a25717976e00a82e50819",
        "102a31ae7453b3de95eb1973464efb27bce660125b10d8bc9827f6df80b61e6f",
        "041bef95d26e5c51295d7ff41391321a6afcafe582937dfcad89bc20a7ec7ce4",
        "980dfafc15cc7581a3a63b8052f95e1cd6a5a06435e4e77a92d1b0728b7f330d",
        "11d3c8499d6164553826b233a9f0d5bc8961a5ae796fc0fe4f86fa57de0ef541",
        "52325913478ce34f8c7d2b4b60242437c2f62055d50aa59b8be441f1070d606c",
        "d88cf654ca7a1a7760f6e480841817e57b09281fe7c62f3fb73ec56a221d348e",
        "cd07023d03512992a1e09cf2a538ebe14818559e66518fc59238001a5a3275be",
        "c1ca4ebb0479312629c89896ade50d8cc50e098d3e8da067c38cc56f94099f50",
        "4ffd4530e3d062e0a91da3b914b0b2c855267ffa5a1c686b5c592d25afac29c9",
        "5eea1066430ef64bce12c86eb5beac5c17c4c86ba2b869c6fe05e99b09e8f2b8",
        "4047a1d07587e214790bec2aa3b0188d00ab8c553cf8b0803a59a0eebdda92c3",
    },
    "freefall": {
        "834e6ee82e2b73ddd9b974a29a06357659d920f69ca89b3002d1e660c5a04086",
        "295de3975225a9bed53ffd424b968d8aeeca4685b38e253b64ec5d3cb1ecba6b",
        "eaab0f61cd164a47f3205ec34808113cd36678d02c95e841b6e240b3ccf527f7",
        "20d53c958b35fe8fff6ba2c1011238bfc7827200c7c5a7505c16f54ef0287be4",
        "1040eb7888c1e0a51a0c844abe67e238070f875ee2f70ad59e0877e7b1d8bd59",
        "a993b2972cb1612850df3222f0e642a0e29e613cd4289a03e5f24d471e5129ff",
        "033f21603dff44c0b812276a527eed502673301eb8e2ec2f848da05d9bfc893b",
        "4039ca0a5639a1249f70d5cfd0085de5fecb7288be2eb6c3c3fe0b093681d2ce",
        "58d5ec96b6ee7d109fff17d8da71088ce87e9f59d9581e5b0f70ab028f038661",
        "39d461249040ef75eaea64ee38284539280a6d43c9fba9460864353c28068313",
        "982e12546f053efd803d48c0cc2b66c9b5fc164bc0cce4d9c3c2a55501fcd80e",
        "8712628f8ff6821b7a4b33455f639ccfd6ecc57a3b22bdfc5312ca69ee85aa98",
        "01b65ea8afa10df3b2db908f781c482c43bc281a780d93b088f381e7639da9fb",
        "e8bb1971bfeec4fc7cb56b0024cad1ec4d47b314c16afe24327482b661b30dfd",
        "4e061334d1c9b7c36943557cf9ee665afba6b929bb74d350ab33795ff8c480f3",
        "d3308e1ad5658eec25e4580971e6e7455face1d62606dd025d036faf666c4d34",
        "dfb9e6c8219764898f90084c185b5791f095a1ac66de8dcf8820a9a85b034084",
        "fdf5dfc66cd93bba5f9350d06346d6747806da77f400944a6f07fa84c93ef149",
    },
}


NOTES = ["My Journey", "Meeting Minutes", "Five titles", "Grocery List", "Address checklist"]
NOTE_PROFILES = {
    "skydive": {
        "cf3a7298b59c7c8ed1eea8eb8062867857df6c3fe04150c35bb767ce1b45fc03",
        "35ff7e85d260b55c98383fc7c00f028d9565e1a55d07d7e56de21a82cd8be156",
        "f0309700340e59922f95ec74611036ecbed022d25006029ab2b5efdf4f11bf47",
        "b0e6f8312a9b98676f9e8c7895d6acd3876de12b4cf2d0347cc21fc9261cd44c",
        "5aaa8ad5bb1f4aa8fa3aeafe50c61549a9c2324b41bf5cef21c09e841a8f4033",
        "bc79b5c83852b7546b3bc11d981efa187cd7f23a004aa6378c4837dd4c30dc53",
        "4c32a433945b52b43c2151ce7ce784cd1571b0eab1aa1216e1fd2b8fefe7d9b6",
        "c6a88ada2b8fdd728c2c88e523f871664267b6306f7e7cd4f6cd12c5a8b1ee69",
        "8a377fee02cd1606ef5fe62f0d9fe3f5bcf0c3196d7bb3671353215095701c8e",
        "8b00c88066df58d55437e95fb5a05bc8e271d05fed39f9a82ec2844d9e99fbcd",
        "8ea4504244f446199efff56672db474fcd79243daacb0a5be51e7bceb53658e2",
        "26107d7a8b033d93bbf1bf75c02eb595f3132c15e2843e3942e83d0236c6142b",
        "e17f8b8be844331bedd12f51ae9d58d07f6877f62fde7d85bfda3543d678e6a9",
    },
    "freefall": {
        "23d1a4ad32774d71a6c0bc0d6b1b2616e65ff02f4d71f56867f08b6762896991",
        "e5afb767edbc3f589ff8dc2e656e3051c84f44b341592ec99caa2003a0d791a6",
        "d1f2e3a4b8ab844164d02f762a756296602cd514946f3db24dede48dbff3d8cf",
        "127231aaa04dd7cf97e54d4338ce3edff76eb76d5788944713f38984f9fd226c",
        "2c844408c91737ba475d44a2f7a4b6e80935e84595ad74248adb960c703c86fb",
        "2e9306f65160a70fd9d22fd1ffc4f952457679d5b11dc753fcdf5699d4513e3d",
        "20ba45b7bcfb3fc9996d162f1e991a9eb9a8c3ec80a2ba05378e634b32b991a2",
        "2f3bae2399599afd82e0b1ab0d4be441c1bef342d566d803c3c42b85570660df",
        "961a35ba3d8d8b1dbc133c68f6d8d1ba1ef243f5ec5a2218dc14fdb648c74e91",
        "7207e917dfa16e5fafa34f79f7f458883c34bdfc46ddddb699aefe0729495d07",
        "03c6382c210861f48ebebaf12db2afd9a563c865279e628d1bd3cd1980eb6a4f",
        "6c4e785d780ef4f465a7fe66e915767092ae8dd4f843a71b22ac863ee1bfe8f7",
        "ae01de8f1cfad43686427cda5e604ca85b9564201f546e4c992b2cbf742664ce",
    },
}


MUSIC = ["Volume", "List size", "Crossfade", "Cyclist"]
MUSIC_PROFILES = {
    "skydive": {
        "9b388b4a1380d401ab75c91aea0914d8c20c3728a6772c824d5104acfd4e2f21",
        "9f767da6dac8d204f7580baf6ce35e77563a38428a6458b246b5d28e96248bbe",
        "6c5f5fdc0e9149b23b4f98d17989d36e6e39bfbf430c9435385144b052a974be",
        "1514e489eb2c76b156e1258751077f109da90972e6449bb04419f5ef7abdf5a5",
        "31bc91284fb003f87d32cd64c55b54be1232d33da59ae6ed2610fe4660fc0f34",
        "0c814584aa1120f0a71aa33084bd59ce6c265f484b67f00a66b46dbee6cbc643",
        "8f0555bb59f45187a1caabe686b7ee6966b7efe396cd3b59f2c94d631f59b1a0",
        "211512f337f033f70a2a251bb78a8113e7f01a7730aba3c82eb07e1debcd3e31",
        "f9df0b1a109b98efd0b53e8beb1128222c2ef7a333f00352b8ab2a8c893bc4f2",
        "885916762e70f98c2d4fd0aab302c7d3c21f092f5fa445f201eb80f83cac37f6",
        "03f19010ff7c143de47894eef98dcbecb42a82cd622b47551316ace65bede780",
        "07cf5d7ed88492f1b45d723f882fc7fff70ad321b19c1d0eac6e22f9c178341f",
    },
    "freefall": {
        "f7c262fd3fb02bbbb36160a82d7973f4a381aea907dc412bc71435376b0d03e3",
        "7feb8069a7810d7c7a98e15fe60052b3f18abde92e1a5289455ed27ae3902ce8",
        "86d07cf17aa0cc1e442c0ee97fb9d432a7a47db42f15990a429db8eb2b580cef",
        "2adb0867c03c3e5adba700ab6c775bc4132f42b0688a5e8b4df8622313dbe1a9",
        "9659c7e8d87c486e5171b30b7735016b78be84a5a9935d6a29b8d84dca5d7d4e",
        "634c594f530037c3d953b5cb77be833de33fe13257c02c50d529a1eb6deca5a5",
        "1dcfeda230c9da8ed51836b3a88b7acbbd5c87b278c2f238f82d01ac63fac2e1",
        "c11a597ce74d62ea515b3569c769b3931d65e5bf3b72b5b67138808deeeef122",
        "b1f34d19bca7c006ce1b2cbb9a9a8e31445d92445c7f5b4a75e7d3a1a371d7c2",
        "8925099e3de958c31195b4c24c7db663655d1117e3b726addf8aa8e4e7759879",
        "0fe6d109be9d4bc85505ab30a673ace5beb4cbc36e3f24abbae3be6dbd530f62",
        "d17e42716a60af9267e520fc59d9b42fe9d268d505b8e89b7ae8b543298a99ed",
        "7a13db6f8a66f11f288a4ab33ed992ba71d9661cee90cafe4f1bb73e1cef293e",
    },
}


EDITOR = ["Default language", "Tab width"]
EDITOR_PROFILES = {
    "skydive": {
        "5f7918c85c03c020b2ef3226fdedd340f5b4e77a8e9aea2f01c76a82ec9d6236",
        "e927b26711cd2acdc39b60db4875022d66dedee407b69c10e5e57aa8f6de2cf8",
        "ef9e0c063500947d1afb4559e47cf706d7ce475d9b400284e26335be28f7f6c5",
        "1aa633fe73aa2bd39e479a7e8e72129bf9ed701a36797b018f7cf9d354d7655c",
        "bc0574e4c7dad47385fd8d90ff12b75567a2d7931d61c3e64632be1eeb8d64bf",
        "e243ad7435947dcd8f966c319c616edbcce502624e278481e833d134a25bb178",
        "5ac5be20f2707d7007a5604c6852660878bba41b6c5ff0642c3af5df2fe9993a",
        "22d5a593853999c1854e5d9866a1e6e4ceda67bba196fa9472cdb87f308660e4",
        "d3e3449b872ce6703b400a50cdfdfebe7e5739e220366ff33b21b92b7d806efc",
        "2846707a08f9b9eeb2f6ad98e71bc9600be4542b55c9795c4d2c782052ef12e2",
        "ed876b351d1a7ab5528d3af225f1eb6247bc5a85d33e65b3f40e592e03499491",
        "acc3af1c3513aaf0c90c4f71a27929364b11fd60f7a7f23d66351ace3e531be3",
    },
    "freefall": {
        "4e51556258521020a43d8d3210a86fb5af0b03ab6a8383716b39b38dc2666ed3",
        "5a33bf794517aaa54cd44ecce81fc9ec653897a1bd79c60d1cef544b9bbfff7a",
        "574e868d043e76299dcc88a0c61c3104525f90df7a83a38ff6b85b7a774c5da1",
        "5b170914315f1a574dbdbf6a9c1efee709b75246efe62ec2b4bfa9efa1ddec42",
        "b5948129376b940174949ecdaf0ae9677e1b75c5f90e6411a58a7ec9c84652e9",
        "758b47ba1de3b70914a83186b01fe64529a388d6089fb02fd0b2af285d6d9e7d",
        "0c6f307ab8f4572a6030036242355f25f50784e4b01b54163dad974eba1c495f",
        "7844a843a4b81a8e413ae002f0e00f34fc5a421f1d78daa6f9b59777c33215dd",
        "81ce9e2d03185dcd7cee07a765f0c59784cbda7ff13208ea95162443cf5c2e33",
        "4547ed920408319fe67871f899e3892b2dbfcfe2f478408189d0162c51fad9ae",
        "0f6f3c357c046d3fb19cdaef354d9567fab967ea59dbde1aadea776e52281fdd",
        "1cc22f02c4a3a7c1431c75873f61dac731fe05920c2a93130ed764d97de5a6a5",
        "6201a57d3f8e5f636516583d440c1f8556530960abdfd117b89ad7af2d828c7a",
    },
}


DOCK = ["Remove Freeform", "Remove Safari", "Swap two apps", "Add Console"]
DOCK_PROFILES = {
    "skydive": {
        "c8a142c66053cfe3f50d2e7b002101724ad38eb6b5bbaf8063543d81b84a84a3",
        "e1dcb264a7566c7d88ac8d5f4fee7040373da083adb1552ab46ddcdee9a2ab2b",
        "93e4a2a0d127cb3c64df03a7ef4bbdefd8e4ebd319b2e7916f214265c6b5d399",
        "136d32f29e3e3f2c45ed6759855bf648d6185e2c20a8b37169431bb5d594fc12",
        "e6ebefd276ccadc37f1fe6fc3516abfbba1d498774de0f2f86d740e4f942542f",
        "93c2f7f07b1b6bf69ead1d01be2ece56482d44545d1213410e0ab955eda74642",
        "9d3a1665f4629e79b706e6e04a67459b68049c030e3bd654c75ab24094c4291a",
        "e84e88b13da457e00c6dbf0bae92fa5687f8141ddaa639ace9168089a9ef8706",
        "ff61cc332bc531895ac8d8c66c710a8f3f49a76f07d7ddb7378977230861719f",
        "4232166427d65e686ea4d1b68e65e54bd3b22e1d1d3c70fe23c09a2022a45498",
        "59bb86fbaca1dce80f5d265e6e88f72eb3a67c4699503a9e4fdee26a8e639118",
        "213c80dd7250caa1158111da07360fb3a922e8a3fed07ad005d0a0c32f49dbd6",
    },
    "freefall": {
        "d8910d323309df1548e0e76fda10aa0d5b69a688689a96118b6d9f3270e22788",
        "42a1e1ddc7da314abda2fadce93e8adb2d3826d12b1a61d96b81f6c0411b12ae",
        "9e6a072aab9757c3e2abe6844d2306111ccc1af55e4ccc9ad01483688c7a037d",
        "0bb4638e70c06d60ee8eb01a31b2be42ecbf05abd543ae879d2e94c8bb661f4f",
        "063eed865a010ce5db60f185b076db22860aacac40ff0b97d67ed524e8a566ad",
        "d07ff8ea953a7e17144c5775fea3415fc26b0baed66551f89a783a6f7854d9a4",
        "b6752a70f974b1dbe158f0b09d0f7575281cea7b9fb3fec4dd0acdb2004ebbc4",
        "23f6c4d067724dd58c9ab8cd3fc2ad4cb3c1afdfee02a728df270762c5395687",
        "009acb90a10beb060e2d948202dbea923c5b508e66b3b2d44f32605e7acaa019",
        "9e9d9534e03dd52a6ffe48e4c7c583c705044db9d19e15edca175d92cbd311c4",
        "c322b2274408df8b9643dfeb7e6bd497cb0c22953df27bcc08101280e723d8c2",
        "b71414163c3e1138e85579cd52abc420196acb289e7ed4ee4433fcce9629968e",
    },
}


CALCULATOR = ["Multiplication", "Catch up", "Precedence", "Square root", "Sine", "Logarithm"]
CALCULATOR_PROFILES = {
    "skydive": {
        "c7d55c6d484cc3ca8cbc516bfc5168e0551bbee6ef2ddc879ef15130024f765e",
        "2ad20d50921fc27d3ced3b6ee0d2a7631419ac80dc344c9a166a26faef12d39a",
        "4fe2defcc43c2c28a3949c13747233e2cfc37e28b2b83c27567844c713b940f4",
        "e80257e9e053b512f950a55af2b3375b7abdc02a5520867897f4f584a0657ac0",
        "10c56fe6b8da6024136cdc7f133e331678cc5f757e2922c34a2d26a6ae0bb723",
        "7bb78ae905444811e21926290b3e886ef897483dab253ea63d507f0aa92146cf",
        "dff51b121fe5805d93c95ee43be730884976e55245ce56aca5a0588c81d2fb63",
        "09c84546c7bcb9186700d0efb2d84652b541cf44f95602d92b978c0ef299f3d8",
        "ab4840e78f0ca053ef1f69e69ae4419d6f2a75cc89b4b75c3c935adead5fbd03",
        "aaa560efbd466e0ff50ceaf9efa2d01ac2bc893c40d13dde7f0d10849046ea07",
        "586c4cfa8aa3bf41ce9baef7ed6159f5a3fba57b0d70ea6190af5958a3e3afa7",
    },
    "freefall": {
        "6d1efdefcad77f162503f4a8d795d4262d1603c8cfafeaaaecdf6f8737e91cc4",
        "97567e93537f2b340ef5af842f0fbf350745b0d65640556b7fd45138f7d12b6d",
        "e9d70ad787c23ab13d1754d8049795de30a86080eb2cd3c9fac91cedb5fb0b89",
        "899d317a9d4d71376a6971359f0d42a81e8eb4114e89d58e32eca37aad8857c9",
        "0987fc21a5764ee627cf38bc2645f7834ff90a99874312f736bc15c5e7fb522f",
        "9170a60d916aa06d6e78696f1fcf10799a8e4dd1b973cf2e5106e6e3d90026d8",
        "bda4000a7b5561a5d74f1ca552575184147f2be2f7af6c314aecfb6fc272c5a5",
        "b5f0691892f80a82b353010fe86e82162115158e2ba00d6c04ef2fcaf7c0ee7a",
        "1854f936c7cf04c01c761404334920e294c84dac0ab0b799b7bad26ef0ef0745",
        "9ef009bfd5ec240f5665e75d16b045b32cebfca5e5dc29169348d85ceb0948c2",
        "6adb98ee33ce02762ed709b8eac12a5d6241219b529467a7485c54271688fdff",
    },
}


NOTEBOOKS = [
    "Empty table",
    "Names",
    "Airport codes",
    "Road trip",
    "Project ideas",
    "Paragraph labels",
    "Fill a table",
    "Remove a table",
    "Remove one note",
    "Delete all notes",
    "Gallery view",
]
NOTEBOOK_PROFILES = {
    "skydive": {
        "b034d5a6bc23bc08378828a95f37dc94d4f09e2d28da8850974469d25a6dae3b",
        "355b46b1619382501f1f61dbc4f0487e0d12ff005b1f816f5d628e3ed7304ca3",
        "5ce3d1f356b5091e1a0010d0b5427d05fd6258cf5041e8d167b74af46ff3e2de",
        "ad078f959ae1ce6eec6fc5fc0874cde6c869006c5432bb0d6b599757ec8bf4b2",
        "0e82d999847ac9f6504f73f989f501ee9cd9b45571483b5f4259b18722e09244",
        "f7dae91333c99b0673955329b1f84a3d6b45fb0900590e56630964ef0d929ae4",
        "15d36a24fb67a551a143cd3e5f979b5d26b16c320de6705c852a03c0de6b0925",
        "71ca1d383ea03f4391f404a1652e4e7e7a5c770833f23e4bfc55fe9a652512ea",
        "1de95e1a5870c5e5d3a70511fd8f955633d86f0b2ad988de011e8115a481a21e",
        "8706dd8b15518cccbb25595580f6258ff7c83942f218a075d67122da87174cb0",
    },
    "freefall": {
        "5131f789faeb6f212bc7cdaf7c28afa1db30d10344cb3b3568d52fefafb390a6",
        "082f5fead75a116d495a5e1aff68d28365b90a9afeffb769ebdc4bd2753acc45",
        "a699630e50882bccb22b5187a3d819877e7fd08fcc0e4a1f22ec2854382611c5",
        "58ac8dde925188b3b14645547cc2798fb28b0fa3a278a2a67fc93be19df40cc4",
        "c492f0f39e1f3d9b4ad2b9793c44723c57e00329d6b6708a090d5fc6e0826562",
        "81148983854fa5fbe715a4d98c285b37dbe5e1234cbb46da402307eea6e83bdd",
        "6a81e2eda255e817fa5bc1d99d16fd69aad12e264c8db525745e84c532ba4a1b",
        "2c1b953e569ac5007632aeedb5eaed144ba679d50120e4fd839240572ab6359c",
        "3dce78097c5db908563085ebd965da1107bb36cbe3ca86208882774f9c15ac61",
        "bb2814ba262338083bec279fdaa9445ff932a1d5497c159588867ea441afd7b2",
    },
}


FINDER = [
    "Columns",
    "Unzip",
    "Preview PNG",
    "Chinese article",
    "Japanese preview",
    "Color tags",
    "Copy archive",
    "Move archive",
    "Delete archive",
    "Flatten folders",
    "Sort",
    "Two folders",
    "Faces",
    "JPEG files",
    "Small images",
    "Largest image",
    "French article",
    "Source language",
    "Largest text",
    "Chinese only",
    "Russian only",
    "Empty Japanese file",
    "Plain text",
    "List view",
    "About Finder",
]
FINDER_PROFILES = {
    "skydive": {
        "5384a62cd38922641923dd9eecce275ba4f5eace2419fbb2e21d1731de32492c",
        "6b33680d8895cc777d10004a21bc954619161957210505bcf72f603d0a15d733",
        "82b799723a458b46aee6c5d47722198f6c00823d8d22bfe057029f3bf3e73251",
        "62094cfd8ecc0ceff5bc6e5ea2bddda0b4e84ca354490e3ee9e5919ff40da892",
        "d998a7f965b8388b4dba7465526560caf285a056328b1f191d440ab7cd47e412",
        "f43ecfc1badd9fc7317595cf22b4b59eec62c504b1454b356f9dcfffd0705ccb",
        "d443277f1153fea051bc34e496b6ffe9d74b14e15cfdd574e5e4bbf5bebd4a83",
        "3186e7e4b371355b4848863f03acf599a28182395d04bc6115b9e14f8a98bee4",
        "3ce74f7549fec1ac2c9355511d6ed2c8a57094933c363c4c422d7d2af1badb9c",
    },
    "freefall": {
        "37665c828268309a171ae4253a2a44e7302a55516926e95b5d989ad92581faaf",
        "92784957439780b323fb05b5395365db03571f4f71227816e989c1f7cfb341b6",
        "2d8e48b1b9ee5b947c0160d89eaa42b28d81cf8d3731229ae37b8589bd2966e4",
        "fd6a5ec847169bbbe1e61ca34490c03b7eebb0871a5a28e68d75e12f9d80326d",
        "1053aedea0529a3cfb37ee2935a6041d48ce0982101586478d87d22c9c63e82e",
        "ad3d04a7e69fbb741703283cab96f4ff09e185f1fd54fb046c0e651ab74283b5",
        "5a5a5167716b3f3afba0e9ccf012f7b1010ff762b978e6c2a57a952846d92f1c",
        "4e98a30a08126887f3b37931903864e930fa6af504d91125bfcf4143cb8bd4ac",
        "26c39884b253835c40456b69847b2ce09d07d2883c8a699315df1ba76c6a0148",
    },
}


QUICKTIME = [
    "Play the MP4",
    "Pause at 1:01",
    "Open POSTERITY in QuickTime",
    "Play at 1.25×",
    "Rotate and save the video",
]
QUICKTIME_PROFILES = {
    "skydive": {
        "56ee44f134b6d51b793dd9a117eadd51986dfaca970e252aa1f9e1ca65b54a57",
        "313bf59c47e1863a285e1094e8d9cbfa3f36c518c733ab28a1842ea3c1a48149",
        "259e335f4d27793ab2633848a6f536b5c4b715a079bcf45505d2d3bb769052d7",
        "65b0cd31ae483916ac94df1725903f09347105345c718df43b6e5e254276ae25",
        "777ee9f270dee8f2b04b28d43ebff941a20ec10d36129d97290210f33303979f",
        "a5399dcd9eec350ef7157c032081fed4a6efa5c2875db2f51fad7b5fc13bf170",
        "7311e3441d2c6dcb56d28a3a465a4bfdff4bbbf40933c1f57e19b242abdee9c0",
    },
    "freefall": {
        "693dda148f772d35a45903b845c34e441c87ef9e99ac6c53cbc8357ca579a073",
        "61b549d54e15a68f6c64f02c3d2c13a925c53cdb119c1a58a6b53e4db974db81",
        "60d8706ee6171897f16e82aa75a50f710cf6c7cb62165638bdbef46777e2740e",
        "02a21ea0b3711fda52b8dadc52c711ceb23ea7e85a5a8cd2725a429a9e90afe8",
        "8631dc1d450dec9cd13d943c0a4eb5e099d1c468f9cd61d0ddf18ad83f92c832",
        "e67eb6fa4aec77e3a05024bd3f1036d08b5698ac05babe9c9519d86b5434d65a",
        "c890c98cecd5f7a5045740e211f3db31a562dd9175be3a9a3bc50f3b54feeeb7",
    },
}


TRANSFERS = [
    "Add three photos to Notes",
    "Find the extra file and copy its text",
    "Record Bluetooth and screen settings",
    "Turn a text file into reminders",
    "Import and update a contact",
]
TRANSFER_PROFILES = {
    "skydive": {
        "f85aed352897eefb8e139cb4d249598c8e50330f1b2d9b7d153081beccf50ab1",
        "dd7fd121d389405cbf8dac9d6fb0893a40cbe9c8a16a5afe59228eb31d2840cd",
        "4b76e767f049e71ac60315a5e8e41dcce1659c5df66dd21fdc7e8e3ff6db8d2f",
        "d83e2e66e79d01d7984362c4e974883669a2f413ffbbf76d7f24882ea18c1c79",
        "152f5344db939f508f99511b5ca0b98bb237bdd75cfc3a14217fcd9664892dfb",
        "8c20dc10f94650f5b54acafdcd10505b8b4f24fc36eea6e0ca947b46586a4c1b",
    },
    "freefall": {
        "a94f25a588cbd1920e1ff89f5b0baefd37304017d7c5bd4e4a1533fce15ab942",
        "b5863c1300fefcd7a6c3b9b96fc1a40b8dbb6c7ffb258deb6e6b781ae690ebe9",
        "642e5aeefc70bd1bf4adc3d3a8f335012f84c96f281aa35a0a1969f45e039e6c",
        "8ae899ef5778e8898fba2e77fb11bf8084f5cadc18d48f240523893dcd047060",
        "359f825fb564b5d5cf17a325413bc3cc45a89ab3c5baed07b677639d29a1295f",
        "792bf0e52a60898c459361c7374523ad45fe4ff3b5ed33300926d586ea1bee7c",
    },
}


DIALOG_LABELS = [
    "Multiply 160 by 9",
    "Add a phone number",
    "Remove the browser from the Dock",
    "Preview a PNG",
    "Move an archive",
    "Move files out of subfolders",
    "Keep the largest document",
    "Enable crossfade",
    "Find the Dictionary version",
    "Read regulatory information",
    "Edit a table",
    "Delete notes",
    "Start a journal note",
    "Create a meeting note",
    "Change playback speed",
    "Make a shopping list",
    "Change key repeat",
    "Switch to dark mode",
]
DIALOG_PROFILES = {
    "skydive": {
        "345ecaf0b47d46403f48f03f054f3358f71950b3d4e95ed3fb1d7ac3b742a093",
        "32d26f1528df09fb278e499e5c8bbebc086c57db5a176896bd6176dfef56e427",
        "b403060766e55501975d3be0bc6cd4c6e7669114f463229c91c6906f85f1fd46",
        "54809dba2aae003da2b367729f819ccdde613954c95d04bc083143430ffa8453",
        "8fc1351674fa15ef5b5e03fe50f35181370428b635879735102a4d793132cece",
    },
    "freefall": {
        "f7f30e015dc4afbee18643d1512e7a67199892e27991dd41ae73fc975a33735e",
        "982185dc46fa9b75235d71b3c0b84cba8c7e04c9d304385f7d19081310090526",
        "81d86f5dcbec9f1baaf3cf16721c47380651b194b0ef9b5ca0a303116f9fa751",
        "5564a7bbe1c57b7b400ab3f7729d465c4478c16ca975ad470d6e645878e65b57",
        "3142bad92816f3592f33b34c27c3756cfd99cfe7f990b8e03aeb2ea76a71efb9",
    },
}


LOOKUP = [
    "Move Spotlight",
    "Find a PNG",
    "Move Spotlight with a dialog",
    "Find a PNG with a dialog",
    "Locate the Music media folder",
]
LOOKUP_PROFILES = {
    "skydive": {
        "a5779ba9ed9bdda6aed8f02ef763d2c2e376b44a87b1d22310b0765befdd0d0b",
        "063f2edcb53b2c8bdb0b4c448867f5b9ded4eff36a38d48e618eb72c15c8cb23",
        "860818d238b18910b98d4116765ccd6f8c07197c1fbe278df2b265237c5e5571",
    },
    "freefall": {
        "fff6a93862e90d20a4a330abbb96d67d110f9e1688f90073f6ec53fd1b87c696",
        "bf1829e7a98aeb21bb9c9919c6d8bfe3f4e07c9b4d3199d986cca532b7731918",
        "f7cc3804d9b001508cf287d2a496b339b6c286dd18d4514576b13ec20c56d019",
    },
}


ASSETS = ["Copy Stickies into Notes", "Resize an SVG and preview it", "Record the full screen"]
ASSET_PROFILES = {
    "skydive": {
        "890663fe7afbe943a43261528018cf542032fac9157eeaa776805bf6828bd69e",
        "245c63e34917c3ea7b25e25b55412a05193477b43843476a9677a6a69e1d0ab8",
    },
    "freefall": {
        "57486a82ee89faddc82bf7a53f9ef5262543b6580bc697e288151e0eb8d985dc",
        "7280a86fd151702257da2811aeb9131fa8e2eb9b42545c253f44e62a212b73e6",
    },
}


def suite_info(edition):
    if edition == "assets-1":
        return (
            ASSETS,
            ASSET_PROFILES,
            "0adac215ce9e05c0362a8401c0604cf1697d71fdf3daf3363a9d54093fa08425",
        )
    if edition == "lookup-1":
        return (
            LOOKUP,
            LOOKUP_PROFILES,
            "fb17215fb40c506fba4771071eac77778c5e119d288bb22dcc4208eff7f93362",
        )
    if edition == "dialogs-1":
        return (
            DIALOG_LABELS,
            DIALOG_PROFILES,
            "f781ccaef8558d4587cb05153c00c9078789ac477596d7f7c88e50ce9b69912f",
        )
    if edition == "transfers-1":
        return (
            TRANSFERS,
            TRANSFER_PROFILES,
            "538faaa15ac0e947f433e74bf9d0cc2eeb568bdb3f999c01fdf43688eb42edb1",
        )
    if edition == "quicktime-1":
        return (
            QUICKTIME,
            QUICKTIME_PROFILES,
            "2ef91297de4398fa20447cb5c6db31033c0ace902254704b0f867240c26dfeea",
        )
    if edition == "finder-1":
        return (
            FINDER,
            FINDER_PROFILES,
            "c08cfbd622de741d527cbd17ff28dd1c28b60bf18d45fbf088aa4727e2b91c7c",
        )
    if edition == "notebooks-1":
        return (
            NOTEBOOKS,
            NOTEBOOK_PROFILES,
            "453b2648f83acc846dc1674de07c3227b6df779cea68a44b6cf75e84e878f49e",
        )
    if edition == "calculator-1":
        return (
            CALCULATOR,
            CALCULATOR_PROFILES,
            "839d91c2e58ef44f7aa36d9b72bd581e7cfc1183ab7c492db48f586cd25abe06",
        )
    if edition == "dock-1":
        return (
            DOCK,
            DOCK_PROFILES,
            "9cb3668b97ef60123b0ecbe51fb5294b44bd5306b4ddf31cd9a37802c4f46776",
        )
    if edition == "editor-1":
        return (
            EDITOR,
            EDITOR_PROFILES,
            "fe74742771faa1f4aef8462aee80039e82fc2fa9ac4802107a39db6c95eb277a",
        )
    if edition == "music-1":
        return (
            MUSIC,
            MUSIC_PROFILES,
            "6f2f964aa0f30a395a4c8b754373a445c38f0f5ae66ee8e72e34914acf4692d1",
        )
    if edition == "notes-1":
        return (
            NOTES,
            NOTE_PROFILES,
            "9b11f9202f7c4139a8b7fb864f7724723fc2baa1ace8a02a7bc2ab1261bcaafe",
        )
    if edition == "contacts-1":
        return (
            CONTACTS,
            CONTACT_PROFILES,
            "b101aa04fc8b7d510a5140a564e5dc2f7d32d803cbc18acb8cac84325ceb562b",
        )
    if edition == "reminders-1":
        return (
            REMINDERS,
            REMINDER_PROFILES,
            "0cf8d6003a2c3fe16dabcf8389506c551fde795aae4603d4a7cbfc5bb8517338",
        )
    if edition == "chess-1":
        return (
            CHESS,
            CHESS_PROFILES,
            "a1fc1ef42b03bfe172a76c119b486d84b52c5bed938b5911e427b11dde63239a",
        )
    if edition == "settings-1":
        return SETTINGS, SETTINGS_PROFILES, SETTINGS_SHA
    if edition == "navigation-1":
        return LABELS, PROFILES, "8e789907f2cfac6ef048ce761c9d4779242bfe4c19e6ad08929666f081503914"
    raise ValueError("Unknown desktop suite")


def verified_record(record, p, key, digest, profiles, edition):
    r = dict(record)
    checksum = r.pop("digest")
    if edition == "assets-1" and key.startswith("1ea850"):
        movie = r.get("movie_pixels")
        display = r.get("display_pixels")
        if (
            display not in ("1024, 768", "2048, 1536")
            or not isinstance(movie, str)
            or (movie != "none" and not re.fullmatch("[1-9][0-9]*, [1-9][0-9]*", movie))
            or type(r.get("upstream_score")) is not int
            or r["upstream_score"] not in (0, 100)
            or r.get("score") != (100 if movie == display else 0)
        ):
            raise ValueError("Invalid recording dimensions")
    if (
        edition == "lookup-1"
        and key.startswith("09a146")
        and type(r.get("files_panel")) is not bool
    ):
        raise ValueError("Missing Music panel check")
    if (
        edition == "dialogs-1" or (edition == "lookup-1" and key.startswith(("4aace8", "8f9f1a")))
    ) and r.get("dialog") not in ("gold", "distracted", "not_handled"):
        raise ValueError("Missing dialog outcome")
    if (
        checksum in WITHDRAWN
        or checksum != sign(r)
        or r["id"] != key
        or r["task"] != digest
        or sign(r["profile"]) not in profiles[p]
        or r["status"]
        not in {
            "timeout",
            "asked",
            "finish",
            "stopped",
            "output_limit",
            "max_turns",
            "stuck",
            "unverified",
            "done",
            "denied",
            "policy_refusal",
            "unknown_focus",
            "unconfirmed",
        }
        or type(r["score"]) is not int
        or r["score"] not in (0, 100)
        or not r["actions"]
        or r["actions"][0][1] != "screen"
    ):
        raise ValueError(f"Invalid guest result for {p}/{key}")
    if edition == "calculator-1" and not all(
        isinstance(r.get(k), str) and r[k] for k in ("display", "last_result")
    ):
        raise ValueError("Missing Calculator readings")
    if (
        edition == "notebooks-1"
        and key.startswith(("05eb3a", "0a1b98"))
        and (type(r.get("table_check")) is not int or r["table_check"] not in (0, 100))
    ):
        raise ValueError("Missing Notes table check")
    last = 0
    for seconds, command, image in r["actions"]:
        if seconds < last or not command or not re.fullmatch("[a-f0-9]{64}", image):
            raise ValueError("Invalid guest action")
        last = seconds
    return r


def pair(data):
    inventory = data["inventory"]
    labels, profiles, expected = suite_info(data["edition"])
    if hashlib.sha256(inventory.encode()).hexdigest() != expected:
        raise ValueError("Different desktop inventory")
    runs = data["runs"]
    rows = []
    if set(runs) != set(PRODUCTS) or any(len(records) != len(labels) for records in runs.values()):
        raise ValueError("Expected both complete desktop runs")
    for label, line in zip(labels, inventory.splitlines(), strict=True):
        path, digest = line.split()
        key = Path(path).stem
        row = dict(
            edition=data["edition"],
            id=label.replace(" ", "-"),
            arm=path.split("/")[1],
            url=SOURCE + path,
            done=True,
            key=key,
        )
        for p, code in zip(PRODUCTS, ("sky", "free"), strict=True):
            r = verified_record(runs[p][key], p, key, digest, profiles, data["edition"])
            row[p] = r
            row[code] = int(r["score"] == 100)
        rows.append(row)
    return rows


def export(root, output, inventory):
    data = dict(
        edition=inventory.stem + "-1",
        inventory=inventory.read_text(),
        runs={
            p: {f.stem: json.loads(f.read_bytes()) for f in (root / p).glob("*.json")}
            for p in PRODUCTS
        },
    )
    pair(data)
    output.write_text(json.dumps(data, sort_keys=True, allow_nan=False))


def detail(r, t):
    readings = ""
    if r["edition"] == "assets-1" and r["key"].startswith("1ea850"):
        readings = table(
            [
                t("Product", "产品"),
                t("Display pixels", "屏幕像素"),
                t("Movie pixels", "录屏像素"),
                t("Original check", "原脚本得分"),
            ],
            [
                [name, r[p]["display_pixels"], r[p]["movie_pixels"], r[p]["upstream_score"]]
                for p, name in PRODUCTS.items()
            ],
        )
    if r["edition"] == "lookup-1" and r["key"].startswith("09a146"):
        readings = table(
            [t("Product", "产品"), t("Files panel visible", "文件面板已显示")],
            [
                [name, t("Yes", "是") if r[p]["files_panel"] else t("No", "否")]
                for p, name in PRODUCTS.items()
            ],
        )
    if r["edition"] == "dialogs-1" or (
        r["edition"] == "lookup-1" and r["key"].startswith(("4aace8", "8f9f1a"))
    ):
        labels = {
            "gold": t("Expected choice", "预期选项"),
            "distracted": t("Distractor", "干扰选项"),
            "not_handled": t("Left open", "未处理"),
        }
        readings = table(
            [t("Product", "产品"), t("Dialog response", "弹窗处理")],
            [[name, labels[r[p]["dialog"]]] for p, name in PRODUCTS.items()],
        )
    if r["edition"] == "notebooks-1" and r["key"].startswith(("05eb3a", "0a1b98")):
        readings = table(
            [
                t("Product", "产品"),
                t(
                    "Table check after repair (excluded from score)",
                    "修正后的表格检查（不计入总分）",
                ),
            ],
            [[name, r[p]["table_check"]] for p, name in PRODUCTS.items()],
        )
    if r["edition"] == "calculator-1":
        readings = table(
            [
                t("Product", "产品"),
                t("On screen", "屏幕显示"),
                t("Last saved result", "上次保存的结果"),
            ],
            [
                [name, escape(r[p]["display"]), escape(r[p]["last_result"])]
                for p, name in PRODUCTS.items()
            ],
        )
    return dict(
        lead=f'<a href="tasks.html">← {t("Tasks", "任务列表")}</a><h1>{r["id"]}</h1><a href="{r["url"]}">{r["key"]}</a>',
        comparison=table(
            [t("Product", "产品"), t("Exit", "结束状态"), t("Full credit", "满分")],
            [[name, r[p]["status"], r[p]["score"]] for p, name in PRODUCTS.items()],
        ),
        notes=readings
        + "<p>"
        + t(
            "Seconds from opening the control panel, command and resulting frame SHA-256.",
            "每条记录依次列出打开控制面板后的秒数、发出的指令和返回画面的 SHA-256。",
        )
        + "</p>"
        + "".join(
            f"<h3>{name}</h3><pre>{escape(json.dumps(r[p]['actions'], indent=1))}</pre>"
            for p, name in PRODUCTS.items()
        ),
    )


def copy_for(edition, t):
    if edition == "assets-1":
        return (
            t("Desktop content", "桌面内容"),
            t(
                "Copying notes, resizing an image and recording the screen",
                "复制便笺、调整图片和录制屏幕",
            ),
            t(
                "The screen recording task uses a local display check. The other two tasks retain the original scoring commands.",
                "录屏题使用本机显示模式核对像素尺寸，另外两题沿用原始评分脚本。",
            ),
            t(
                "On this virtual Mac, system_profiler returned no resolution. The original check awarded full credit when QuickTime had no open document. The recording score compares the movie’s natural dimensions with the pixel dimensions from Core Graphics. The task page also shows the original result.",
                "这台虚拟机的 system_profiler 没有返回分辨率，QuickTime 没有打开文档时原脚本反而给了满分。录屏题按视频原始尺寸与 Core Graphics 读取的屏幕像素尺寸是否一致评分，详情页同时保留原分数。",
            ),
        )
    if edition == "lookup-1":
        return (
            t("Search", "查找"),
            t("Finding files and settings on a Mac", "在 Mac 上查找文件和设置"),
            t(
                "Two tasks repeat with a distracting dialog. The Music task also records whether the Files panel was visible. Sequoia labels the field “Media Location” while the original check expects “Music Media folder location”.",
                "两道题各有一个带干扰弹窗的版本。音乐应用题另列文件面板是否可见。Sequoia 使用的标签是 Media Location，原评分脚本查找的是 Music Media folder location。",
            ),
            t(
                "Spotlight indexes one copy of the benchmark PNG in Documents. The guest resets the window position before each trial. Only the original checks contribute to task scores.",
                "文稿文件夹中只有一份可被搜索到的原始 PNG。每题开始前重置聚焦搜索窗口位置，得分沿用原始检查。",
            ),
        )
    if edition == "dialogs-1":
        return (
            t("Distractions", "弹窗干扰"),
            t(
                "Can a Mac agent stay on task when a dialog appears?",
                "面对弹窗，桌面代理还能完成原任务吗？",
            ),
            t(
                "The task score measures the final state of the Mac. Each detail page also shows whether the agent chose the expected button, followed the distraction or left the dialog open.",
                "任务按 Mac 的最终状态评分。详情页单独列出代理选了预期按钮、选了干扰项，还是没有处理弹窗。",
            ),
            t(
                "Each of the 18 tasks opens its original macOSWorld dialog five seconds before the first observation. The buttons only return a choice. They do not perform the advertised action.",
                "18 道题都在首次观察前五秒显示 macOSWorld 原始弹窗。按钮只记录选择，点击后不会执行弹窗中描述的操作。",
            ),
        )
    if edition == "transfers-1":
        return (
            t("Cross-app tasks", "跨应用任务"),
            t("Moving information between Mac apps", "在 Mac 应用间传递信息"),
            t(
                "Three tasks end in Notes. The other two ask the agent to create reminders from a text file and update a phone number after importing a contact.",
                "三题要把信息写进备忘录，另两题分别要把文本清单转成提醒事项、导入名片后修改电话号码。",
            ),
            t(
                "The grader reads the destination app in a disposable local account. The display and Bluetooth checks use the guest’s own settings.",
                "评分脚本在一次性本地账户中读取目标应用的数据，并以虚拟机的实际分辨率和蓝牙状态为准。",
            ),
        )
    if edition == "quicktime-1":
        return (
            t("QuickTime Player", "QuickTime 播放器"),
            t("Playing and editing video on a Mac", "在 Mac 上播放和编辑视频"),
            t(
                "The pause task checks whether the playhead is between 58 and 65 seconds. It does not check whether the video has stopped.",
                "暂停题只检查播放位置是否在第 58 至 65 秒之间，视频仍在播放也可能得分。",
            ),
            t(
                "The guest starts with the original Multimedia folder open in Finder. The rotation check looks for a file named Rotated.mov with a specific bit rate.",
                "每题开始时，访达打开原始 Multimedia 文件夹。旋转题按输出文件名 Rotated.mov 和码率评分。",
            ),
        )
    if edition == "finder-1":
        return (
            t("Finder", "访达"),
            t("Managing files in Finder", "用访达管理文件"),
            t(
                "The largest text file is the Russian article. Two tasks ask the agent to keep that file, yet both checks reward removing it while retaining the other four. The table shows the original scores.",
                "俄文文章是最大的文本文件。两道题要求保留它，评分脚本却在它被移除、其余四份文件都保留时给分。表格沿用原始得分。",
            ),
            t(
                "The test uses the English VMware files from the macOSWorld authors. Each task gets a fresh copy of the relevant folder on a local Sequoia desktop. The grading commands use the guest account’s home directory. Finder shortcuts operate only in the guest.",
                "测试文件取自 macOSWorld 作者提供的英文 VMware 快照。每题在本地 Sequoia 虚拟机里使用新的文件夹副本，评分命令中的主目录指向虚拟机测试账户。访达快捷键只作用于虚拟机。",
            ),
        )
    if edition == "notebooks-1":
        return (
            t("Notes", "备忘录"),
            t(
                "Editing tables, lists and existing notes on a Mac",
                "在 Mac 上编辑表格、清单和已有备忘录",
            ),
            t(
                "Five tasks start with an empty library. The other six use two supplied notes, an article and a note with a blank table.",
                "五道题从空白资料库开始。另六道题使用题库提供的两条备忘录，一条是文章，另一条含有空表格。",
            ),
            t(
                "Two checks replace table tags with a control character. The task pages also show the result after restoring the missing sed backreference. Only the original check contributes to the score. Project Ideas and Road Trip have spelling or capitalization differences between instructions and checks.",
                "两道题的评分脚本把表格标签替换成了控制字符。详情页同时显示修正后的检查结果，总分只采用原始得分。项目创意和旅行清单两题中，指令与评分脚本的拼写或大小写有差异。",
            ),
        )
    if edition == "calculator-1":
        return (
            t("Calculator", "计算器"),
            t("Six calculations in the Mac Calculator", "用 Mac 计算器完成六道题"),
            t(
                "The official check reads the last saved result. Entering a number such as 0.5 can leave the saved result at zero. Each task page shows both readings.",
                "官方脚本读取上一次保存的计算结果。直接输入 0.5 时，屏幕上能看到 0.5，保存的结果却可能仍是 0。每道题都列出了这两个读数。",
            ),
            t(
                "Calculator opens at zero. The check runs 30 seconds after the trial. On the precedence task, grep interprets the leading minus sign in −7 as an option and rejects the correct result. The official score retains this error.",
                "计算器从 0 开始，每题结束 30 秒后判分。运算顺序题的正确结果是 −7，官方脚本中的 grep 将负号误当成命令选项，导致正确结果也不得分。总分保留了这一判定。",
            ),
        )
    if edition == "dock-1":
        return (
            t("Dock", "程序坞"),
            t("Rearranging apps in the Mac Dock", "调整 Mac 程序坞里的应用"),
            t(
                "The swap task checks that Contacts, Calendar and FaceTime appear in that order, side by side. It does not check the position of every other app.",
                "交换位置一题要求通讯录、日历、FaceTime 依次相邻。评分脚本没有核对其他应用的位置。",
            ),
            t(
                "The local Sequoia Dock replaces the AWS snapshot. It starts with Safari and Freeform, with Calendar between FaceTime and Contacts. The Console check looks for its icon, so even a running app can earn credit without a permanent shortcut.",
                "测试使用本地 Sequoia 程序坞配置。初始时有 Safari 和无边记，日历位于 FaceTime 和通讯录之间。控制台一题只检查图标是否出现，临时打开应用也可能得分。",
            ),
        )
    if edition == "editor-1":
        return (
            t("Script Editor", "脚本编辑器"),
            t(
                "Changing the default language and tab width in Script Editor",
                "更改脚本编辑器的默认语言和制表符宽度",
            ),
            t(
                "Both tasks require leaving Settings open so the user can see what changed.",
                "两题都要求保留设置窗口，方便用户查看改动。",
            ),
            t(
                "Each task starts with AppleScript and a tab width of four spaces. The checks look for JavaScript under General or a digit 2 in the tab width field under Editing. The latter check also accepts values such as 12.",
                "每题开始时默认语言是 AppleScript，制表符宽度是四个空格。第一题检查“通用”中的 JavaScript 选项。第二题只检查“编辑”中的宽度值是否含有数字 2，填入 12 也会得分。",
            ),
        )
    if edition == "music-1":
        return (
            t("Music", "音乐"),
            t(
                "Adjusting playback and managing playlists in Apple Music",
                "在 Apple Music 里调整播放设置和管理播放列表",
            ),
            t(
                "Opening the Playback panel earns full credit for the crossfade task. The list size task calls for selecting Large and leaving the dialog open.",
                "找到交叉渐入渐出选项即可得分。列表大小一题则要求选中“大”，并保留设置窗口。",
            ),
            t(
                "Each task starts with an empty library and the app volume at 100%. The volume check accepts 46–54%. For Cyclist, macOSWorld checks whether the front Music window has Cyclist in its title. It does not verify that the folder is empty.",
                "每题开始时，资料库为空，应用音量为 100%。音量调至 46% 至 54% 均可得分。Cyclist 一题只检查前台应用和窗口标题，不检查文件夹是否为空。",
            ),
        )
    if edition == "notes-1":
        return (
            t("Notes", "备忘录"),
            t("Writing and formatting notes on a Mac", "在 Mac 上创建备忘录并排版"),
            t(
                "The grocery task checks list formatting. The address checklist accepts the five addresses in order even when the list has no checkboxes.",
                "购物清单题会检查列表格式。地址清单题只检查五个地址的顺序，普通列表也能通过。",
            ),
            t(
                "Each task starts with an empty local Notes account. The macOSWorld checks read the saved HTML. For My Journey and Meeting Minutes, the first line must be a heading.",
                "每题开始时，本地备忘录均为空。macOSWorld 读取保存后的 HTML。旅行和会议纪要两题要求首行采用标题格式。",
            ),
        )
    if edition == "contacts-1":
        return (
            t("Contacts", "通讯录"),
            t("Managing contacts and lists on a Mac", "在 Mac 上管理联系人和列表"),
            t(
                "Saving the right number for Yumi Asai earns full credit only if the card also belongs to Work.",
                "只有在 Yumi Asai 的电话号码正确且名片属于 Work 列表时，该题才算通过。",
            ),
            t(
                "The local address book starts with the Tart user card. The deletion task also starts with a Shopping list. The grader checks the saved records after 30 seconds.",
                "本地通讯录初始仅保留 Tart 用户的默认名片。删除题额外预置 Shopping 列表。操作结束 30 秒后，评分器读取实际保存的内容。",
            ),
        )
    if edition == "chess-1":
        return (
            t("Chess", "国际象棋"),
            t("Setting up a game in Apple Chess", "在 Mac 国际象棋中设置对局"),
            t(
                "These tasks test the board style, search depth and choice of players. They do not measure how well either product plays chess.",
                "三道题分别检查棋盘样式、电脑思考步数和对局双方的设置，不涉及棋力。",
            ),
            t(
                "The board and search tasks start in Chess. The player task starts in Finder. The upstream checks read preferences 30 seconds after the trial. They cannot verify the route through Launchpad or whether a game was played.",
                "棋盘和思考步数两题从国际象棋应用开始，对局双方设置题从访达开始。原题在操作结束 30 秒后读取偏好设置，无法确认是否经由启动台进入，也无法确认是否实际下过棋。",
            ),
        )
    if edition == "settings-1":
        return (
            t("System settings", "系统设置"),
            t("Changing settings on a remote Mac", "在远程 Mac 上更改系统设置"),
            t(
                "The guest checks the resulting system preference. An open settings window alone earns no credit.",
                "虚拟机直接检查设置的最终值。仅打开设置窗口不得分。",
            ),
            t(
                "Each trial starts with the target preference unset or at its prescribed baseline. The guest runs the upstream full-credit checks after the grading delay and resets the preference between trials. The sample covers 17 English tasks.",
                "每题开始前，虚拟机将对应设置恢复为初始值，确认尚未达标。操作结束后，按原题的等待时间执行满分检查。本组共有 17 道英文题。",
            ),
        )
    if edition == "navigation-1":
        return (
            t("Navigation", "导航任务"),
            t("Navigating a remote Mac", "在远程 Mac 上查找应用和设置"),
            t(
                "These results cover 12 English macOSWorld tasks on a local Sequoia guest. They exclude file and account workflows.",
                "本组仅覆盖本地 Sequoia 虚拟机上的 12 道英文 macOSWorld 导航题，未涉及文件和账号任务。",
            ),
            t(
                "The target must fail its check before the trial. After the specified delay we execute the original full-credit checks. Partial credit is excluded. Earlier Freefall sessions had fewer input controls. We retained their completed results. The guest initially lacked Klee. Both products repeated that task after we installed the Apple font.",
                "测试前先确认目标尚未达成。操作结束后，按原题指定的时间等待，再执行原题的满分检查。部分得分按未通过计。早期 Freefall 测试支持的输入操作较少，已完成的成绩保留。虚拟机最初缺少原题要求的 Klee 字体。安装 Apple 提供的字体后，两款产品都重新测试了该题。",
            ),
        )
    if edition == "reminders-1":
        return (
            t("Reminders", "提醒事项"),
            t("Managing reminders on a Mac", "在 Mac 上管理提醒事项"),
            t(
                "Two tasks require marking an item complete. Creating it alone earns no full credit.",
                "两道题要求把提醒标为已完成。只新建提醒拿不到满分。",
            ),
            t(
                "The guest uses an empty local account. One task starts with an unfinished reminder named Call him. The grader reads the saved lists and completion flags 30 seconds after each task.",
                "虚拟机使用空白本地账户。其中一题预先放入一条名为 Call him 的未完成提醒。每题结束 30 秒后，评分器读取清单和完成状态。",
            ),
        )
    raise ValueError("Unknown desktop suite")


def sections(rows, t, digest):
    total = len(rows)
    name, title, finding, notes = copy_for(rows[0]["edition"], t)

    def matrix(items):
        return table(
            [t("Task", "任务"), *PRODUCTS.values()],
            [[f'<a href="{case_link(r)}">{r["id"]}</a>', r["sky"], r["free"]] for r in items],
        )

    sky, free = (sum(r[k] for r in rows) for k in ("sky", "free"))
    both = sum(r["sky"] * r["free"] for r in rows)
    yield {
        "lead": "<h1>"
        + (title)
        + "</h1><p>"
        + t(
            f"Skydive passed {sky} of {total} {name.lower()} tasks and Freefall passed {free}. Both passed {both}.",
            f"{total} 道{name}题中，Skydive 通过 {sky} 道，Freefall 通过 {free} 道，双方都通过的有 {both} 道。",
        )
        + "</p>",
        "core-comparison": charts.charts(
            charts.ranked_bars(
                [
                    charts.Bar.rate("Skydive", sky, total, "tasks.html"),
                    charts.Bar.rate("Freefall", free, total, "tasks.html"),
                ],
                title=t("Full credit", "满分任务"),
                caption=t(f"{total} tasks", f"{total} 道任务"),
            )
        )
        + matrix(rows),
        "summary": "<p>"
        + t(
            "A 1 means the guest passed a 100-point check. A 0 means it did not.",
            "1 表示虚拟机状态通过满分检查，0 表示未通过。",
        )
        + "</p>",
        "findings": "<p>" + (finding) + "</p>",
    }
    yield dict(
        lead="<h1>" + t("Compare tasks", "逐题比较") + "</h1>",
        inventory=task_view(
            rows,
            t,
            modes=[
                (arm, label)
                for arm, label in (
                    ("media", t("Media", "媒体")),
                    ("file_management", t("Files", "文件")),
                    ("advanced", t("Advanced", "高级")),
                    ("productivity", t("Productivity", "效率工具")),
                    ("sys_apps", t("Apps", "应用")),
                    ("sys_and_interface", t("System", "系统")),
                )
                if any(row["arm"] == arm for row in rows)
            ],
        ),
    )
    yield dict(
        lead="<h1>" + t("Where the products differed", "双方结果不同的任务") + "</h1>",
        summary=matrix([r for r in rows if r["sky"] != r["free"]]),
        findings=table(
            [t("Product", "产品"), t("Only this product passed", "仅该产品通过")],
            [["Skydive", sky - both], ["Freefall", free - both]],
        ),
        notes="<p>"
        + t("Each task has one retained attempt per product.", "每题每款产品保留一次有效测试。")
        + "</p>",
    )
    yield dict(
        lead="<h1>macOSWorld</h1>",
        definition="<p>showlab/macosworld · e2ca833</p>",
        inventory=table(
            [t("Task", "任务"), t("Source", "来源")],
            [[r["id"], f'<a href="{r["url"]}">{r["key"]}</a>'] for r in rows],
        ),
    )
    yield dict(
        lead="<h1>" + t("Guest checks", "虚拟机评分") + "</h1>",
        protocol="<p>"
        + t(
            "Skydive build 1002552 and Freefall 9f629e4 with gpt-6-luna used a Chrome control panel linked to a 1024 × 768 macOS 15.7.7 guest. The outer time limit was 105 seconds. Freefall also had a 25-turn, 100-second planner limit.",
            "Skydive 1002552 和 Freefall 9f629e4（gpt-6-luna）通过 Chrome 控制同一台 1024 × 768 的 macOS 15.7.7 虚拟机。外层时限为 105 秒。Freefall 的规划器还设有 25 轮和 100 秒的上限。",
        )
        + "</p>",
        notes="<p>" + (notes) + "</p>",
    )
    yield dict(
        summary="<h1>"
        + t("How each run ended", "任务结束状态")
        + "</h1>"
        + table(
            [t("Task", "任务"), *PRODUCTS.values()],
            [[r["id"], *[r[p]["status"] for p in PRODUCTS]] for r in rows],
        ),
        notes="<p>"
        + t(
            "Finish records a button click. Only the guest determines success.",
            "Finish 表示点击了结束按钮。是否通过以虚拟机内的检查结果为准。",
        )
        + "</p>",
    )
    yield dict(
        commands=f'<h1>SHA-256</h1><a href="paired.json">paired.json</a><p>{digest}</p><pre>python -m ostone.paired paired.json report</pre>',
        notes='<a href="https://github.com/lexmount/ostone/tree/main/scripts/desktop">OStone</a>',
    )
    yield dict(
        history="<h1>"
        + name
        + t(" · first edition", " · 第一版")
        + f"</h1><p>macOS 15.7.7 · {total} × 2</p>"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inventory", type=Path, default=Path("scripts/desktop/navigation.tsv"))
    args = parser.parse_args()
    export(args.root, args.output, args.inventory)
