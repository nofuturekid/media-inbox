/** About 45 invented folders in several levels, some with long names, to try out large collections. */
type Tree = { [name: string]: Tree };

const none = (...names: string[]): Tree => Object.fromEntries(names.map((name) => [name, {}]));

/** Main folders for videos, each with everything inside. */
export const collection: Tree = {
  'Concerts and festivals': {
    'Open air': none('Harbour stage', 'Meadow of a thousand lanterns', 'Rooftop sessions'),
    'Chamber music': {
      'String quartets': none('Rehearsals', 'Complete recordings of the winter season'),
      'Piano evenings': {},
    },
    'Jazz in the old power station by the river': {},
  },
  Documentaries: {
    Nature: none('Deep sea', 'Mountains and glaciers', 'Birds of the northern wetlands'),
    History: none('Lighthouses', 'Railways and the people who built them'),
    Science: {},
  },
  'Courses and tutorials': {
    Woodworking: none('Joints', 'Furniture for very small apartments'),
    Cooking: none('Bread', 'Soups'),
    Languages: {},
  },
  'Films from the independent cinema around the corner': {
    Comedies: {},
    Thrillers: {},
    'Short films': none('Animated', 'Student competition'),
  },
  Travel: {
    'By train': none('Night trains', 'Narrow gauge railways through the high mountain valleys'),
    'By bicycle': {},
    Islands: {},
  },
  'Talks and conferences': none('Design', 'Open source', 'Astronomy for absolute beginners'),
};

/** Creates them one after the other; `post` answers with the id of the new folder. */
export async function createAll(
  post: (folder: object) => Promise<{ id: number }>,
  shared: (index: number) => boolean = () => true,
) {
  let count = 0;
  const add = async (tree: Tree, parent: number) => {
    for (const [name, inside] of Object.entries(tree)) {
      const { id } = await post({ name, parent });
      count++;
      await add(inside, id);
    }
  };
  for (const [index, [name, inside]] of Object.entries(collection).entries()) {
    const main = { name, parent: null, kind: 'video', shared: shared(index) };
    count++;
    await add(inside, (await post(main)).id);
  }
  return count;
}
